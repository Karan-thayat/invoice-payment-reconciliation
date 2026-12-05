"""Reads each bank line: who it names, what it references, and whether it is a
customer payment at all (returns and non-customer credits are set aside first)."""

import re
from collections import defaultdict

from .text import words

_NAMEISH = re.compile(r"^[A-Z]{4,}\d{1,3}$")
_CUE = re.compile(r"\b(?:INV|INVOICE|BILL|REF)\b[\s.:#]*(?:NO\b[\s.:#]*)?((?:\d{2,6}\b[\s,&/]*)+)")


def analyse_lines(lines, ledger, cfg):
    stop = set(cfg.rail_words) | set(cfg.gateways) | set(cfg.return_words) | ledger.short_prefixes
    non_customer = set(cfg.non_customer_words)
    gateways = set(cfg.gateways)
    for b in lines:
        desc = b.description.upper()
        b.ref_numbers = tuple(re.findall(r"\d{6,}", desc))
        if b.amount <= 0:
            b.excluded = "debit"
            continue
        refs, rest = set(), desc
        if ledger.full_no_re:
            for m in ledger.full_no_re.finditer(desc):
                inv = ledger.by_no.get(m.group(0).replace(" ", ""))
                if inv:
                    refs.add(inv.id)
            rest = ledger.full_no_re.sub(" ", rest)
        tails = []
        for m in _CUE.finditer(rest):
            tails += [int(t) for t in re.findall(r"\d{2,6}", m.group(1))]
        rest = _CUE.sub(" ", rest)
        refs |= ledger.find_po_refs(rest)
        toks = words(rest)
        b.gateway = any(t in gateways for t in toks)
        name_toks = [t for t in toks if t not in stop
                     and (t.isalpha() or _NAMEISH.match(t))]      # 'SHOP24' is a name, a UTR is not
        b.name_text, b.customers = _match_name(name_toks, ledger)
        if not b.customers and any(len(t) >= 3 for t in name_toks):
            b.unknown_payer = True
        for t in tails:                              # 'BILL 0412' -> the invoice ending 0412
            hits = ledger.by_tail.get(t, [])
            if b.customers:
                hits = [i for i in hits if i.customer_id in b.customers]
            if len(hits) == 1:
                refs.add(hits[0].id)
        if b.customers and refs:                     # a reference to someone else's invoice is noise
            own = {i for i in refs if ledger.invoices[i].customer_id in b.customers}
            refs = own or refs
        b.ref_invoices = frozenset(refs)
        if not refs and any(t in non_customer for t in toks):
            b.excluded = "non-customer credit"
    mark_reversals(lines, cfg)
    return lines


def _match_name(tokens, ledger):
    """Longest run of name words that identifies at least one customer."""
    n = len(tokens)
    for size in range(n, 0, -1):
        for start in range(0, n - size + 1):
            name = "".join(tokens[start:start + size])
            hit = ledger.customers_named(name)
            if hit:
                return name, frozenset(hit)
    return "".join(tokens), frozenset()


def _share_reference(a, b) -> bool:
    for x in a.ref_numbers:
        for y in b.ref_numbers:
            if x[-6:] == y[-6:] or x in y or y in x:
                return True
    return False


def mark_reversals(lines, cfg):
    """A credit that is later sent back settles nothing: exclude both sides."""
    credits = defaultdict(list)
    for b in lines:
        if b.amount > 0:
            credits[b.amount].append(b)
    returns = set(cfg.return_words)
    for d in lines:
        if d.amount >= 0:
            continue
        pool = [c for c in credits.get(-d.amount, ())
                if c.date <= d.date and (d.date - c.date).days <= cfg.reversal_days
                and not c.excluded.startswith("reversed")]
        if not pool:
            continue
        shared = [c for c in pool if _share_reference(c, d)]
        looks_like_return = any(t in returns for t in words(d.description))
        if shared:
            victim = shared[-1]
        elif looks_like_return:
            victim = pool[-1]                        # nearest earlier credit of that amount
            for other in pool[:-1]:                  # cannot tell which one bounced: be careful
                other.excluded = other.excluded or "possibly reversed"
        else:
            continue
        victim.excluded = f"reversed by {d.id}"
        d.excluded = f"reversal of {victim.id}"
