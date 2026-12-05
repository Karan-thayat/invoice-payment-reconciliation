"""Loads the CSV files and builds the lookups every later stage relies on."""

import bisect
import csv
import os
import re
from collections import Counter, defaultdict
from datetime import date, timedelta

from .model import BankLine, Customer, Invoice
from .text import compact, digits_tail, to_paise, words

_TRADING = re.compile(r"(?:trades?|trading|doing business|d/b/a|dba|known)\s+as\s+['\"“‘]?"
                      r"([A-Za-z0-9][A-Za-z0-9 &.\-]*?)['\"”’]?(?:\s+and\b|[,;.]|$)", re.I)


def _rows(data_dir, name):
    path = os.path.join(data_dir, name)
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


class Ledger:
    """Customers, invoices and FX rates, indexed for fast lookup."""

    def __init__(self, data_dir, cfg):
        self.cfg = cfg
        self.customers = {}
        self.invoices = {}
        self.by_customer = defaultdict(list)
        self.by_no = {}                       # 'KS/26-27/0416' -> Invoice
        self.by_tail = defaultdict(list)      # 416 -> [Invoice]
        self.by_po = defaultdict(list)        # compact PO -> [Invoice]
        self.po_suffix = defaultdict(list)    # last 8+ digits of a numeric PO -> [Invoice]
        self.fx = {}
        self.amount_count = Counter()
        self._name_index = defaultdict(list)  # first 4 letters -> [(key, customer_id)]
        self._load_customers(_rows(data_dir, "customers.csv"))
        self._load_invoices(_rows(data_dir, "invoices.csv"))
        for r in _rows(data_dir, "fx_rates.csv"):
            try:
                self.fx[(r["currency"].strip().upper(), date.fromisoformat(r["date"].strip()))] = \
                    float(r["inr_per_unit"])
            except (KeyError, ValueError):
                continue
        inr = sorted((i.amount, i.id) for i in self.invoices.values() if i.currency == "INR")
        self._inr_amounts = [a for a, _ in inr]
        self._inr_ids = [i for _, i in inr]
        self.foreign = [i for i in self.invoices.values() if i.currency != "INR"]
        prefixes = {re.sub(r"\d+\D*$", "", n) for n in self.by_no}
        self.short_prefixes = {words(p)[0] for p in prefixes if words(p)}
        alt = "|".join(sorted((re.escape(p) for p in prefixes if p), key=len, reverse=True))
        self.full_no_re = re.compile(rf"(?:{alt})\s?\d+") if alt else None

    # ------------------------------------------------------------------ loading
    def _load_customers(self, rows):
        suffixes = set(self.cfg.company_suffixes)
        for r in rows:
            cid = (r.get("customer_id") or "").strip()
            if not cid:
                continue
            legal = (r.get("legal_name") or "").strip()
            aliases = [a.strip() for a in (r.get("known_aliases") or "").split(";") if a.strip()]
            notes = (r.get("notes") or "").strip()
            c = Customer(cid, legal, aliases, notes)
            toks = words(legal)
            while toks and toks[-1] in suffixes:
                toks.pop()
            c.core = "".join(toks)
            c.keys = {k for k in [compact(legal), c.core] + [compact(a) for a in aliases] if len(k) >= 4}
            c.trading = {compact(m.group(1)) for m in _TRADING.finditer(notes)} - {""}
            for k in c.keys | c.trading:
                self._name_index[k[:4]].append((k, cid))
            self.customers[cid] = c

    def _load_invoices(self, rows):
        for r in rows:
            try:
                inv = Invoice(
                    id=r["invoice_id"].strip(), customer_id=r["customer_id"].strip(),
                    invoice_no=r["invoice_no"].strip(), po=(r.get("po_number") or "").strip(),
                    description=(r.get("description") or "").strip(),
                    amount=to_paise(r["amount"]), currency=(r.get("currency") or "INR").strip().upper(),
                    invoice_date=date.fromisoformat(r["invoice_date"].strip()),
                    due_date=date.fromisoformat(r["due_date"].strip()))
            except (KeyError, ValueError):
                continue                       # a malformed row cannot be matched safely
            tail = digits_tail(inv.invoice_no)
            inv.tail = int(tail) if tail else -1
            self.invoices[inv.id] = inv
            self.by_customer[inv.customer_id].append(inv)
            self.by_no[inv.invoice_no.upper()] = inv
            if inv.tail >= 0:
                self.by_tail[inv.tail].append(inv)
            po = compact(inv.po)
            if len(po) >= 5:
                self.by_po[po].append(inv)
                if po.isdigit():
                    for n in range(8, len(po)):
                        self.po_suffix[po[-n:]].append(inv)
            self.amount_count[(inv.currency, inv.amount)] += 1
        for lst in self.by_customer.values():
            lst.sort(key=lambda i: (i.due_date, i.id))

    # ------------------------------------------------------------------ lookups
    def customers_named(self, name: str) -> set:
        """Customers whose legal name, alias or trading name agrees with a (possibly
        truncated) compact name such as 'KAVERIPHAR'."""
        if len(name) < 5:
            return set()
        out = set()
        for key, cid in self._name_index.get(name[:4], ()):
            if key.startswith(name) or (name.startswith(key) and len(key) >= 5):
                out.add(cid)
        return out

    def is_trading_name(self, name: str, cid: str) -> bool:
        return any(t.startswith(name) or name.startswith(t) for t in self.customers[cid].trading)

    def inr_invoices_between(self, low: int, high: int) -> list:
        lo = bisect.bisect_left(self._inr_amounts, low)
        hi = bisect.bisect_right(self._inr_amounts, high)
        return [self.invoices[i] for i in self._inr_ids[lo:hi]]

    def expected_inr(self, invoices, pay_date) -> list:
        """Rupee amounts we would expect for these invoices on `pay_date`.
        Returns [(paise, is_fx)]; FX invoices give one option per usable rate day."""
        if all(i.currency == "INR" for i in invoices):
            return [(sum(i.amount for i in invoices), False)]
        options = []
        for shift in range(-self.cfg.fx_day_slack, self.cfg.fx_day_slack + 1):
            day = pay_date + timedelta(days=shift)
            total = 0.0
            for i in invoices:
                rate = 1.0 if i.currency == "INR" else self.fx.get((i.currency, day))
                if rate is None:
                    break
                total += i.amount * rate
            else:
                options.append((int(round(total)), True))
        return options

    def find_po_refs(self, text_upper: str) -> set:
        """Invoices whose PO number appears in the text, however it is punctuated."""
        toks = words(text_upper)
        found = set()
        for i, tok in enumerate(toks):
            joined = ""
            for j in range(i, min(i + 5, len(toks))):
                joined += toks[j]
                if len(joined) >= 5 and joined in self.by_po:
                    found.update(inv.id for inv in self.by_po[joined])
            if len(tok) >= 7 and any(ch.isdigit() for ch in tok):
                for k in range(1, len(tok) - 5):          # 'POINDPO26557' hides 'INDPO26557'
                    if tok[k:] in self.by_po:
                        found.update(inv.id for inv in self.by_po[tok[k:]])
                if tok.isdigit() and tok in self.po_suffix:
                    found.update(inv.id for inv in self.po_suffix[tok])
        return found


def load_bank(data_dir) -> list:
    lines = []
    for r in _rows(data_dir, "bank.csv"):
        try:
            lines.append(BankLine(id=r["txn_id"].strip(), date=date.fromisoformat(r["date"].strip()),
                                  description=(r.get("description") or "").strip(),
                                  amount=to_paise(r["amount_inr"])))
        except (KeyError, ValueError):
            continue
    lines.sort(key=lambda b: (b.date, b.id))
    return lines
