# Invoice Payment Reconciliation

Kestrel matches incoming bank payments to open invoices and explains each decision. It handles transfers that settle several invoices, invoices paid in two installments, and payments that arrive short because of fees or exchange rates. The engine returns automatic matches and a queue for human review. Each bank transaction and invoice can appear in at most one group.

In the synthetic demo, transfer `B00004` pays invoices `I1004` and `I1006` together. The combined amount is exact, the payer is identifiable, and the remittance email agrees on the amount and date. Transfer `B00001` also fits a pair of invoices, but the supporting evidence is limited to the amount. The engine sends that group for review.

## Run the sample

From the repository root, use Python 3.11 or later. Generate a fictional ledger and its expected matches locally with the included fixture generator. The customer count and seed below reproduce the example above.

```bash
python3 tests/synth.py demo 24 9
python3 -m kestrel demo/data
python3 run.py --data demo/data --answers demo/answers.json --json
python3 -m unittest discover -s tests -v
```

With default prices and no model calls, the engine automatically matched 65 of the 68 generated payment groups and sent the other three to review. All 68 groups agreed with the generated answers.

## Project architecture

The engine reads four CSV files from the input directory for bank transactions, customers, invoices, and exchange rates. It also reads customer emails from its `remittances/` subdirectory. [kestrel/engine.py](kestrel/engine.py) coordinates the following stages.

```mermaid
flowchart TD
    records["Customers, invoices and FX rates"] --> ledger["ledger.py · index records"]
    bank["Bank transactions"] --> parse["bankparse.py · identify payers and reversals"]
    advice["Remittance emails and optional scans"] --> remit["remit.py · extract payment evidence"]
    ledger --> parse
    ledger --> remit
    parse --> match["matching.py · propose and rank groups"]
    remit --> match
    rules["rules.py · check settlement amounts"] --> match
    match --> policy["decide.py · compare match and review values"]
    policy --> output["Automatic matches, review groups and decision reasons"]
```

## Why the engine works this way

- **Keep financial checks reproducible.** Python rules check amounts, fees, discounts, and currency conversions against the ledger. An optional model client can extract references from scanned advice or selected emails. Its output goes through the same checks, and the engine limits the time and money spent on extraction.
- **Bound the search for split and batch payments.** Customer identity, dates, and amount ranges narrow the invoice pool before the matcher tries combinations. This lets one transfer cover several invoices without trying every subset in the ledger.
- **Weigh competing explanations.** Two customers can owe the same amount. The matcher combines payer aliases, invoice and purchase-order references, remittance evidence, and payment timing. It compares groups that compete for the same invoice or bank line before assigning confidence.
- **Make review costs explicit.** The decision policy compares the expected value of accepting a group, requesting review, and leaving it unmatched. It selects the highest-value groups first and skips overlaps. To see how a different wrong-match penalty affects the review queue, run `python3 run.py --data demo/data --answers demo/answers.json --prices prices.json` with your own overrides.
- **Give each rule a clear home.** Add a settlement behavior in [rules.py](kestrel/rules.py), adjust tolerances in [config.py](kestrel/config.py), or extend remittance parsing in [remit.py](kestrel/remit.py). The separation lets each change be tested against a small fixture.

## Use the engine from Python

```python
from kestrel.engine import run

result, details = run(data_dir="demo/data", prices={}, llm=None)
for decision in details["decisions"]:
    if decision["action"] == "review":
        print(decision["bank_ids"], decision["invoice_ids"], decision["why"])
```

Use `result["matches"]` and `result["needs_review"]` when you only need the grouped IDs. Use `details["decisions"]` for the estimated confidence and supporting evidence, and `details["report"]["excluded"]` to inspect bank lines set aside during parsing.
