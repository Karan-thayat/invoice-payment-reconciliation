"""The pipeline: load -> set noise aside -> gather evidence -> propose groups ->
weigh them -> decide by expected value."""

import time

from .bankparse import analyse_lines
from .config import DEFAULT
from .decide import Policy, build_output, select
from .ledger import Ledger, load_bank
from .matching import Matcher, link_remittances
from .remit import load_remittances


def run(data_dir, prices, llm, cfg=DEFAULT):
    """Returns (result, details). `result` is what solve() hands back; `details`
    explains every decision for debugging and review."""
    started = time.time()
    deadline = started + cfg.run_seconds
    prices = dict(prices or {})
    ledger = Ledger(data_dir, cfg)
    lines = analyse_lines(load_bank(data_dir), ledger, cfg)
    remittances, report = load_remittances(data_dir, ledger, cfg, llm, prices, deadline)
    links = link_remittances(lines, remittances, ledger, cfg)
    matcher = Matcher(ledger, lines, links, cfg, deadline)
    candidates = matcher.run()
    chosen = select(candidates, Policy(prices))
    result = build_output(chosen, {b.id for b in lines}, set(ledger.invoices))
    report.update(seconds=round(time.time() - started, 2), candidates=len(candidates),
                  timed_out=matcher.timed_out,
                  excluded={b.id: b.excluded for b in lines if b.excluded})
    details = {"report": report,
               "decisions": [{"bank_ids": list(c.bank_ids), "invoice_ids": list(c.invoice_ids),
                              "action": action, "p": round(c.p, 4), "value": round(value, 1),
                              "why": c.reasons} for c, action, value in chosen],
               "candidates": candidates}
    return result, details
