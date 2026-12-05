"""Builds candidate groups, weighs the evidence for each, and turns the weights
into a probability that the whole group is exactly right."""

import bisect
import itertools
import time
from collections import defaultdict

from .model import Candidate, Link
from .rules import Context, best_fit


def link_remittances(lines, remittances, ledger, cfg) -> dict:
    """Tie each remittance to the bank line it talks about: by UTR if possible,
    otherwise by amount and date. A remittance with no bank line is only a promise."""
    eligible = [b for b in lines if not b.excluded]
    by_tail = defaultdict(list)
    for b in eligible:
        for n in b.ref_numbers:
            by_tail[n[-6:]].append(b)
    by_amount = sorted(eligible, key=lambda b: b.amount)
    amounts = [b.amount for b in by_amount]

    def compatible(b, r):
        if b.unknown_payer:
            return False
        return not (b.customers and r.senders and not (b.customers & r.senders))

    def date_ok(b, r):
        if r.pay_dates:
            return any(abs((b.date - d).days) <= 1 for d in r.pay_dates)
        return r.sent is not None and -7 <= (b.date - r.sent).days <= 1

    links = defaultdict(list)
    for r in remittances:
        if not r.payment_like or not (r.senders or r.invoices):
            continue
        hits = {}
        for u in r.utrs:
            for b in by_tail.get(u[-6:], ()):
                near = r.sent is None or abs((b.date - r.sent).days) <= 30
                named_other = b.customers and r.senders and not (b.customers & r.senders)
                if near and not named_other:
                    hits[b.id] = (1.0, "same UTR")
        if not hits:
            found = {}
            for m in r.amounts:
                lo = bisect.bisect_left(amounts, m.paise - m.tol)
                hi = bisect.bisect_right(amounts, m.paise + m.tol)
                for b in by_amount[lo:hi]:
                    if date_ok(b, r) and compatible(b, r):
                        common = any(ledger.amount_count[(i.currency, i.amount)] > 1
                                     for i in ledger.inr_invoices_between(m.paise, m.paise))
                        s = 0.8 if m.tol == 0 and not common else 0.6
                        found[b.id] = max(found.get(b.id, 0), s)
            if len(found) == 1:
                hits = {k: (s, "amount and date") for k, s in found.items()}
            elif 1 < len(found) <= 3:
                hits = {k: (s * 0.4, "amount and date, not unique") for k, s in found.items()}
        if not hits and r.invoices and not r.amounts:      # "paid #437 on 10/09": find it by date
            invs = [ledger.invoices[i] for i in r.invoices]
            found = [b for b in eligible if date_ok(b, r) and compatible(b, r)
                     and _roughly_pays(b, invs, ledger, cfg)]
            if len(found) == 1:
                hits = {found[0].id: (0.7, "date and invoice amount")}
        for bid, (strength, how) in hits.items():
            links[bid].append(Link(r, strength, how))
    return links


def _roughly_pays(b, invs, ledger, cfg) -> bool:
    for exp, is_fx in ledger.expected_inr(invs, b.date):
        slack = exp * (cfg.fx_spread if is_fx else (cfg.gateway_fee if b.gateway else 0)) + cfg.bank_fee_paise
        if -max(100, exp * 0.0002) <= exp - b.amount <= slack:
            return True
    return False


class Matcher:
    def __init__(self, ledger, lines, links, cfg, deadline):
        self.ledger, self.cfg, self.links, self.deadline = ledger, cfg, links, deadline
        self.lines = {b.id: b for b in lines}
        self.eligible = [b for b in lines if not b.excluded]
        self._by_amount = sorted(self.eligible, key=lambda b: b.amount)
        self._amounts = [b.amount for b in self._by_amount]
        self.cands = {}
        self._identity_cache = {}
        self._combos = None
        self.timed_out = False

    # ------------------------------------------------------------------ evidence
    def identity(self, b):
        """(referenced invoice sets, customers this line could belong to)."""
        if b.id not in self._identity_cache:
            cfg = self.cfg
            ref_sets = []
            if b.ref_invoices:
                ref_sets.append((b.ref_invoices, 1.0, "reference on the bank line"))
            customers = {c: (cfg.w_name if len(b.customers) == 1 else cfg.w_name_ambiguous)
                         for c in b.customers}
            for link in self.links.get(b.id, ()):
                r = link.remittance
                if r.invoices:
                    ref_sets.append((r.invoices, link.strength, f"{r.id} ({link.how})"))
                for s in r.senders:
                    w = cfg.w_remit_customer * link.strength / len(r.senders)
                    customers[s] = max(customers.get(s, 0.0), w)
            self._identity_cache[b.id] = (ref_sets, customers)
        return self._identity_cache[b.id]

    def _line_identity(self, b, group, customer):
        """Evidence weight that line `b` belongs with invoice set `group`."""
        cfg = self.cfg
        ref_sets, customers = self.identity(b)
        exact = max((s for refs, s, _ in ref_sets if refs == group), default=0.0)
        partial = any(refs < group or group < refs for refs, _, _ in ref_sets)
        name = customers.get(customer, 0.0) if customer else 0.0
        why = []
        if exact:
            why.append(next(src for refs, s, src in ref_sets if refs == group and s == exact))
        elif partial:
            why.append("reference covers part of the group")
        if name:
            why.append("payer identified")
        weight = max(cfg.w_ref * exact, cfg.w_ref_partial if partial else 0.0, name, 1.0)
        if exact and name:
            weight *= cfg.w_agree_bonus
        if not (exact or partial or name) and (b.unknown_payer or b.customers):
            return cfg.w_conflict, False, ["line names a different payer"]
        return weight, bool(exact or partial), why

    def _score(self, lines, invs):
        cfg, ledger = self.cfg, self.ledger
        group = frozenset(i.id for i in invs)
        owners = {i.customer_id for i in invs}
        customer = next(iter(owners)) if len(owners) == 1 else None
        bank_amount = sum(b.amount for b in lines)
        pay_date = min(b.date for b in lines)
        remits = [l.remittance for b in lines for l in self.links.get(b.id, ())]
        common = len(invs) == 1 and ledger.amount_count[(invs[0].currency, invs[0].amount)] > 1
        contexts = [Context(bank_amount, exp, is_fx, len(lines), any(b.gateway for b in lines),
                            common, remits, group, cfg)
                    for exp, is_fx in ledger.expected_inr(invs, pay_date)]
        fit = best_fit(contexts)
        if fit is None:
            return None
        reasons, weights, referenced = [fit.note], [], False
        for b in lines:
            w, ref, why = self._line_identity(b, group, customer)
            weights.append(w)
            referenced = referenced or ref
            reasons += why
        identity = min(weights)        # a group is only as well identified as its weakest line
        if customer is None and not referenced:
            return None                                   # mixed customers need a reference
        lags = [(pay_date - i.due_date).days for i in invs]
        lo, hi = min(lags), max(lags)
        if -cfg.early_days <= lo and hi <= cfg.late_days:
            timing = cfg.d_in_window
        elif len(invs) > 1 and -cfg.early_days <= lo and hi <= cfg.batch_late_days:
            timing = max(cfg.d_batch_late, cfg.d_ref_override if referenced else 0.0)
        elif referenced:
            timing = cfg.d_ref_override
        elif len(invs) == 1 and -cfg.loose_early_days <= lo and hi <= cfg.loose_late_days:
            timing = cfg.d_out_of_window
            reasons.append("outside the usual payment window")
        else:
            return None
        shape = 1.0
        if len(invs) > 1 and not referenced:
            shape *= cfg.s_batch_unreferenced if identity > 1.0 else cfg.s_batch_anonymous
            reasons.append("batch found by amount")
        if len(lines) > 1 and not referenced:
            shape *= cfg.s_split_unreferenced
            if any(ledger.inr_invoices_between(b.amount, b.amount) for b in lines):
                shape *= cfg.s_split_looks_whole
        if len(lines) > 1 and any(r.partial and group <= r.invoices for r in remits):
            shape *= cfg.s_split_announced
            reasons.append("customer announced a part-payment")
        return Candidate(tuple(sorted(b.id for b in lines)), tuple(sorted(group)),
                         fit.factor * identity * timing * shape, reasons,
                         lag=lags[0] if len(invs) == 1 and len(lines) == 1 else None)

    def _add(self, lines, invs) -> bool:
        if not invs or len({i.id for i in invs}) != len(invs):
            return False
        cand = self._score(lines, invs)
        if cand is None:
            return False
        old = self.cands.get(cand.key)
        if old is None or cand.weight > old.weight:
            self.cands[cand.key] = cand
        return True

    # ------------------------------------------------------------------ proposals
    def _pool(self, cid, day):
        cfg = self.cfg
        return [i for i in self.ledger.by_customer.get(cid, ())
                if -cfg.loose_early_days <= (day - i.due_date).days <= cfg.loose_late_days]

    def _batches(self, b, cid, must=()) -> bool:
        """Same-customer subsets of 2..batch_max invoices that add up to this line."""
        cfg = self.cfg
        must_ids = {i.id for i in must}
        pool = [i for i in self._pool(cid, b.date) if i.id not in must_ids
                and -cfg.early_days <= (b.date - i.due_date).days <= cfg.batch_late_days]
        pool.sort(key=lambda i: abs((b.date - i.due_date).days))
        pool = pool[:cfg.batch_pool]
        explained = any(l.remittance.deduction_note for l in self.links.get(b.id, ()))
        ceiling = b.amount * (1.25 if explained else (1 / (1 - cfg.gateway_fee) if b.gateway else 1.0)) \
            + cfg.bank_fee_paise + 1
        all_inr = all(i.currency == "INR" for i in pool) and all(i.currency == "INR" for i in must)
        base = sum(i.amount for i in must)
        found = False
        for size in range(max(0, 2 - len(must)), cfg.batch_max - len(must) + 1):
            if size == 0:
                continue
            for combo in itertools.combinations(pool, size):
                if all_inr:
                    total = base + sum(i.amount for i in combo)
                    if not (b.amount - 1 <= total <= ceiling):
                        continue
                found = self._add((b,), list(must) + list(combo)) or found
        return found

    def _splits(self, b, inv):
        """A second line that, with this one, completes `inv` (part-payments)."""
        cfg = self.cfg
        if inv.currency != "INR":
            return
        need = inv.amount - b.amount
        if need <= cfg.bank_fee_paise:
            return
        lo = bisect.bisect_left(self._amounts, need - 2 * cfg.bank_fee_paise)
        hi = bisect.bisect_right(self._amounts, need + 1)
        for other in self._by_amount[lo:hi]:
            if other.id != b.id and abs((other.date - b.date).days) <= cfg.split_days:
                self._add((b, other), [inv])

    def _anonymous_batches(self, b) -> bool:
        """For a line with no name: same-customer subsets anywhere in the ledger."""
        if self._combos is None:
            self._build_combos()
        sums, combos = self._combos
        cfg = self.cfg
        lo = bisect.bisect_left(sums, b.amount - 1)
        hi = bisect.bisect_right(sums, b.amount + cfg.bank_fee_paise)
        found = False
        for ids in combos[lo:hi]:
            found = self._add((b,), [self.ledger.invoices[i] for i in ids]) or found
        return found

    def _build_combos(self, cap=400_000):
        cfg, out = self.cfg, []
        for size in range(2, cfg.batch_max + 1):
            for invs in self.ledger.by_customer.values():
                inr = [i for i in invs if i.currency == "INR"]
                for combo in itertools.combinations(inr, size):
                    if (combo[-1].due_date - combo[0].due_date).days <= cfg.batch_late_days:
                        out.append((sum(i.amount for i in combo), tuple(i.id for i in combo)))
                if len(out) > cap or time.time() > self.deadline:
                    break
            if len(out) > cap or time.time() > self.deadline:
                break
        out.sort()
        self._combos = ([s for s, _ in out], [ids for _, ids in out])

    def _propose(self, b):
        cfg, ledger = self.cfg, self.ledger
        ref_sets, customers = self.identity(b)
        for refs, _, _ in ref_sets:
            invs = [ledger.invoices[i] for i in refs]
            if self._add((b,), invs):
                continue
            owners = {i.customer_id for i in invs}
            options = ledger.expected_inr(invs, b.date)
            if len(owners) != 1 or not options:
                continue
            expected = max(e for e, _ in options)
            if b.amount > expected:                       # the line pays these and more
                self._batches(b, next(iter(owners)), must=invs)
            elif len(invs) == 1:                          # the line pays part of it
                self._splits(b, invs[0])
        owners = set(customers) | {ledger.invoices[i].customer_id for refs, _, _ in ref_sets for i in refs}
        for cid in owners:
            pool = self._pool(cid, b.date)
            found = False
            for inv in pool:
                found = self._add((b,), [inv]) or found
            if not found:
                found = self._batches(b, cid)
            if not found:
                for inv in pool:
                    self._splits(b, inv)
        if not owners and not b.unknown_payer:            # nothing but a reference number
            found = False
            for inv in ledger.inr_invoices_between(b.amount - 1, b.amount + cfg.bank_fee_paise):
                found = self._add((b,), [inv]) or found
            for inv in ledger.foreign:
                if -cfg.loose_early_days <= (b.date - inv.due_date).days <= cfg.loose_late_days:
                    found = self._add((b,), [inv]) or found
            if not found:
                self._anonymous_batches(b)

    # ------------------------------------------------------------------ probabilities
    def _compete(self, rounds=4):
        """Probability that each group is exactly right.

        p = weight / (weight of 'nothing' + own weight + weight of every rival that
        wants one of the same bank lines or invoices). A rival counts for less when
        something else, compatible with us, already claims what the rival needs:
        if another line carries invoice X's number, X is not really competing for
        our line. A few rounds of this settle symmetric ties at an honest 50/50."""
        cfg = self.cfg
        cands = list(self.cands.values())
        by_bank, by_inv = defaultdict(list), defaultdict(list)
        for c in cands:
            for b in c.bank_ids:
                by_bank[b].append(c)
            for i in c.invoice_ids:
                by_inv[i].append(c)
        rivals = {}
        for c in cands:
            seen = {}
            for b in c.bank_ids:
                seen.update((x.key, x) for x in by_bank[b])
            for i in c.invoice_ids:
                seen.update((x.key, x) for x in by_inv[i])
            seen.pop(c.key, None)
            rivals[c.key] = list(seen.values())
            c.p = min(cfg.p_cap, c.weight / (cfg.w_none + c.weight + sum(x.weight for x in seen.values())))
        for _ in range(rounds):
            strongest = {c.key: sorted(rivals[c.key], key=lambda x: -x.p)[:4] for c in cands}
            fresh = {}
            for c in cands:
                banks, invs = set(c.bank_ids), set(c.invoice_ids)
                total = cfg.w_none + c.weight
                for r in rivals[c.key]:
                    claimed = 0.0
                    for x in strongest[r.key]:
                        if x is not c and banks.isdisjoint(x.bank_ids) and invs.isdisjoint(x.invoice_ids):
                            claimed = x.p
                            break
                    total += r.weight * (1.0 - claimed)
                fresh[c.key] = min(cfg.p_cap, c.weight / total)
            for c in cands:
                c.p = fresh[c.key]

    def _apply_habits(self):
        """Recurring fixed-fee invoices look identical; a customer's steady payment
        rhythm (learned from this run's confident matches) tells them apart."""
        ledger, lags = self.ledger, defaultdict(list)
        for c in self.cands.values():
            if c.lag is not None and c.p >= 0.9:
                lags[ledger.invoices[c.invoice_ids[0]].customer_id].append(c.lag)
        steady = {cid: sorted(v)[len(v) // 2] for cid, v in lags.items()
                  if len(v) >= 2 and max(v) - min(v) <= 1}
        for c in self.cands.values():
            if c.lag is None:
                continue
            inv = ledger.invoices[c.invoice_ids[0]]
            recurring = sum(1 for i in ledger.by_customer[inv.customer_id] if i.amount == inv.amount) >= 2
            if recurring and inv.customer_id in steady and abs(c.lag - steady[inv.customer_id]) <= 1:
                c.weight *= self.cfg.habit_bonus
                c.reasons.append("matches the customer's regular payment rhythm")

    def run(self):
        for b in self.eligible:
            if time.time() > self.deadline:
                self.timed_out = True                     # keep what we have; never overrun
                break
            self._propose(b)
        self._compete()
        self._apply_habits()
        self._compete()
        return list(self.cands.values())
