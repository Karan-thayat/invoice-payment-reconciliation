# Invoice Payment Reconciliation

A Python engine that matches incoming bank payments to open invoices. It combines bank references, customer aliases, remittance emails, and settlement amounts to decide which invoices a payment covers. It returns two lists, `matches` for automatic reconciliation and `needs_review` for a person to check. Each bank transaction and invoice can appear in only one group.

For example, in the included Kestrel Supplies dataset, bank transaction `B0083` settles invoices `I0092`, `I0093`, and `I0094`. The transfer is ₹11.80 short of their combined total. The engine accepts the difference as a bank fee because the amount fits its fee rule, the bank line carries a reference, and the payer can be identified.

## Run the sample

From the repository root, run the scorer with Python 3.11 or later. The engine uses the standard library and the sample works without an API key.

```bash
python3 run.py --json
```

On the included dataset with default prices and no model calls, the engine matched 100 payment groups automatically and sent five to review. All 105 groups agreed with the reference answers. The scorer reports the counts separately so you can see how much work still needs a reviewer.

To inspect the evidence behind each decision, run the modular implementation from its directory. It prints the bank and invoice IDs, the estimated confidence, and the reasons for each match or review decision.

```bash
(cd kestrel_solution_code && python3 -m kestrel ../data)
```

## How matching works

1. **Identify the payment.** The engine reads the bank statement, customer and invoice records, exchange rates, and remittance emails. It looks for payer names, invoice numbers, purchase orders, and transfer references. It also checks for reversals so a bounced payment does not settle an invoice.
2. **Test possible settlements.** It checks individual invoices, groups of invoices paid by one transfer, and invoices paid in two installments. Amount checks account for bank fees, gateway deductions, foreign exchange spreads, and discounts explained in remittance advice.
3. **Choose an action.** The engine weighs the evidence for competing groups, then compares the expected value of matching, requesting review, or leaving the payment open. You can change the cost of a wrong match or a review with `python3 run.py --prices prices.json`, where the JSON file overrides any of the default prices in `run.py`.

Optional model-assisted extraction uses OpenRouter to read scanned payment advice and selected emails when `OPENROUTER_API_KEY` is set. Python rules check the extracted references and amounts against the ledger before making a decision.

## Use the engine from Python

```python
from solve import solve

result = solve(data_dir="data", prices={}, llm=None)
for group in result["needs_review"]:
    print(group["bank_ids"], group["invoice_ids"])
```

The `data/` directory shows the expected layout for your own inputs. It contains `bank.csv`, `invoices.csv`, `customers.csv`, `fx_rates.csv`, and a `remittances/` folder for emails and their attachments. The separate `answers_dev.json` file is used by the sample scorer.

## Development

The root `solve.py` contains the single-file engine. The modular version under [kestrel_solution_code/kestrel](kestrel_solution_code/kestrel/) separates parsing, settlement rules, candidate matching, and decision policy. [Design decisions](decisions.md) explains the trade-offs behind this approach.

Run the single-file engine’s tests from the repository root. They cover ambiguous payer names, batch and split payments, reversals, model failures, and how review costs affect decisions.

```bash
python3 -m unittest -v test_engine
```
