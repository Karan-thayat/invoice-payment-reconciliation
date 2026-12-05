"""Settlement rules: can this bank amount be explained by these invoices?

Each rule is a small function returning a Fit or None. To teach the engine a new
payment behaviour, add a rule here and list it in RULES; nothing else changes."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Fit:
    kind: str          # exact | fee | gateway | fx | explained
    factor: float      # evidence weight contributed by the amount
    note: str


@dataclass
class Context:
    bank_amount: int
    expected: int          # rupee value of the invoices (paise)
    is_fx: bool
    transfers: int         # number of bank lines (each may lose a bank fee)
    gateway: bool
    common_amount: bool    # other invoices carry the same amount
    remittances: list      # advices linked to the line(s)
    invoice_ids: frozenset
    cfg: object

    @property
    def short(self):
        return self.expected - self.bank_amount


def exact_rule(c):
    if not c.is_fx and abs(c.short) <= 1:
        f = c.cfg.a_exact_common if c.common_amount else c.cfg.a_exact
        return Fit("exact", f, "amount equal to the paisa")


def bank_fee_rule(c):
    if not c.is_fx and 1 < c.short <= c.cfg.bank_fee_paise * c.transfers:
        charge = c.short / 1.18                       # banks add 18% GST to their charge
        tidy = abs(charge - round(charge / 100) * 100) <= 1
        return Fit("fee", c.cfg.a_fee_gst if tidy else c.cfg.a_fee,
                   f"short by {c.short / 100:.2f}, a bank fee")


def gateway_rule(c):
    if c.gateway and not c.is_fx and 1 < c.short <= c.expected * c.cfg.gateway_fee + 1:
        return Fit("gateway", c.cfg.a_gateway, f"gateway fee {100 * c.short / c.expected:.2f}%")


def fx_rule(c):
    if not c.is_fx:
        return None
    slack = max(100, int(c.expected * 0.0002))
    if -slack <= c.short <= c.expected * c.cfg.fx_spread + c.cfg.bank_fee_paise * c.transfers:
        return Fit("fx", c.cfg.a_fx, f"FX conversion, spread {100 * c.short / c.expected:.2f}%")


def explained_rule(c):
    """The customer told us why the amount differs, and the arithmetic agrees."""
    if c.short <= 1 or c.is_fx:
        return None
    fee = c.cfg.bank_fee_paise * c.transfers
    for r in c.remittances:
        if not r.deduction_note:
            continue
        for m in r.amounts:                                  # "discount of Rs.6,709.53"
            if abs(c.short - m.paise) <= max(fee, m.tol):
                return Fit("explained", c.cfg.a_explained, f"deduction stated in {r.id}")
        for pct in r.percents:                               # "2% discount", "TDS @ 10%"
            for base in (c.expected, int(c.expected / 1.18)):   # on the total, or before GST
                if abs(c.short - base * pct / 100) <= max(fee, 100):
                    return Fit("explained", c.cfg.a_explained, f"{pct:g}% deduction stated in {r.id}")
        if (r.invoices == c.invoice_ids and not r.partial
                and c.short <= c.expected * c.cfg.explained_max_short
                and any(abs(m.paise - c.bank_amount) <= m.tol for m in r.amounts)):
            return Fit("explained", c.cfg.a_explained * 0.5,
                       f"{r.id} names these invoices, the amount paid and a deduction")
    return None


RULES = (exact_rule, bank_fee_rule, gateway_rule, fx_rule, explained_rule)


def best_fit(contexts):
    """Try every rule on every expected-amount option; keep the strongest explanation."""
    best = None
    for c in contexts:
        for rule in RULES:
            fit = rule(c)
            if fit and (best is None or fit.factor > best.factor):
                best = fit
    return best
