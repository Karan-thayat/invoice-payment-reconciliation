# Invoice Payment Reconciliation

Kestrel matches incoming bank payments to open invoices and explains each decision. It handles transfers that settle several invoices, invoices paid in two installments, and payments that arrive short because of fees or exchange rates. The engine returns automatic matches and a queue for human review. Each bank transaction and invoice can appear in at most one group.

For example, in the sample data, transfer `B0083` is ₹11.80 short of the total for invoices `I0092`, `I0093`, and `I0094`. The engine identifies the payer, finds a reference on the bank line, and checks that the difference fits its bank-fee rule. Those signals support settling all three invoices with one payment.

## Run the sample

From the repository root, use Python 3.11 or later. The sample runs offline with the standard library.

```bash
python3 -m kestrel data                    # Show each decision and its evidence
python3 run.py --json                      # Score the results against the sample answers
python3 -m unittest discover -s tests -v   # Run the test suite
```

With default prices and no model calls, the engine matched 100 sample payment groups automatically and sent five to review. All 105 groups agreed with the reference answers in `answers_dev.json`.

## Project architecture

The engine reads four CSV files from `data/` for bank transactions, customers, invoices, and exchange rates. It also reads customer emails from `data/remittances/`. [kestrel/engine.py](kestrel/engine.py) coordinates the following stages.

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
- **Make review costs explicit.** The decision policy compares the expected value of accepting a group, requesting review, and leaving it unmatched. It selects the highest-value groups first and skips overlaps. To see how a different wrong-match penalty affects the review queue, run `python3 run.py --prices prices.json` with your own overrides.
- **Give each rule a clear home.** Add a settlement behavior in [rules.py](kestrel/rules.py), adjust tolerances in [config.py](kestrel/config.py), or extend remittance parsing in [remit.py](kestrel/remit.py). The separation lets each change be tested against a small fixture.

## Use the engine from Python

```python
from kestrel.engine import run

result, details = run(data_dir="data", prices={}, llm=None)
for decision in details["decisions"]:
    if decision["action"] == "review":
        print(decision["bank_ids"], decision["invoice_ids"], decision["why"])
```

Use `result["matches"]` and `result["needs_review"]` when you only need the grouped IDs. Use `details["decisions"]` for the estimated confidence and supporting evidence, and `details["report"]["excluded"]` to inspect bank lines set aside during parsing.
