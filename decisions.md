# Decisions

## 1. Hybrid reconciliation architecture — combine deterministic financial rules with selective LLM-based information extraction.
Why: 
Financial calculations require precision and reproducibility. Regular expressions can extract information from most textual remittances, while multimodal LLMs can handle scanned payment advice. Separating extraction from reconciliation (`parse_email()`, `fit()`, `enrich_scans()`) makes it easier to add new document formats and payment behaviours.

Rejected: 
An entirely LLM-based reconciliation system because of cost, latency, hallucinations and unreliable arithmetic.

## 2. Constraint-based candidate generation — generate possible matches using customer identity, dates, amounts and bounded combinatorial searches.
Why: 
One-to-one matching alone cannot handle batch and installment payments. Subset-sum searching supports payments covering multiple invoices, and binary search efficiently identifies complementary installment payments, while customer and date constraints (`generate()`, `identities()`, `expected()`) reduce unnecessary computations.

Rejected: 
Exhaustive enumeration of all possible transaction–invoice combinations because it would become computationally expensive on the hidden dataset.

## 3. Evidence-based confidence scoring — combine multiple independent matching signals to estimate confidence.
Why: 
Different customers can have invoices with identical amounts, and bank descriptions may contain incomplete names. Invoice references, customer aliases, email evidence and payment timing improve reliability, and comparing competing candidates (`candidate_score()`, `learn_offsets()`, `reference()`) helps identify ambiguous matches.

Rejected: 
Exact amount matching and a single fixed matching rule because neither handles ambiguous financial transactions reliably.

## 4. Cost-sensitive reconciliation and conflict resolution — select automatic matching, human review or abstention based on expected monetary value.
Why: 
Incorrect matches incur significantly larger penalties than correct matches earn, and the evaluation uses multiple price sheets. Dynamic expected-value calculations allow the system to adapt to different penalties, while conflict resolution (`select()`) prevents transactions and invoices from being reconciled more than once.

Rejected: 
Maximizing the number of matches or using a fixed confidence threshold regardless of financial penalties. Also considered global optimization, but used greedy conflict resolution to limit computational complexity.

## 5. Modular and extensible platform with controlled LLM usage — separate data ingestion, evidence extraction, financial validation, candidate generation and final decision-making.
Why: 
New payment behaviours can be incorporated without redesigning the entire system, and new financial rules can be added to the validation component. Restricting LLM calls to uncertain cases involving scanned documents keeps the deterministic pipeline operational when the LLM is unavailable, and modular components (`Engine` class, `enrich_scans()`, `solve()`) are easier to test, debug and maintain.

Rejected: 
A monolithic implementation with hard-coded development dataset patterns and unrestricted LLM calls, because it would generalize poorly and introduce unnecessary costs.

