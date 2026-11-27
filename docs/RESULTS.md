# Verification results

## Supplied PS05 bundle

- Parsed **13 statements and 3,657 transactions** across seven banks. The scanned Bank of Baroda PDF contributed **238 rows**. All provided statements reconciled after matching opening/running balances and checking adjacent posting days. OCR-corrected rows retain an OCR reconciliation label.
- Verified all **17 reported UTRs** as statement debits across three complaints. Each method conserved **₹9,95,000** per run. Conservation checks ledger accounting. It does not measure recovery or reference accuracy.
- Detected ATM, cheque, crypto P2P, unobserved merchant and return-to-victim movements. The reported kirana and exporter controls each scored 25/100, below the configured medium-risk threshold of 40.
- Found six accounts shared across complaint trails. A certificate SAN pivot discovered an unreported domain and linked two complaint namespaces through a shared IP lead. Simulated records provide a separate case-review view and require the IP, valid source port and time or explicit session interval before an allocation is linked.
- Ran the `predict` command directly on the supplied ZIP. Repeated training regenerated the bundled model and metrics byte-for-byte.

## Held-out model benchmark

The independent generator produced 72 train, 24 validation and 24 test cases. The final block contains 384 accounts and 76 positive labels. Thresholds were selected using validation F1. PR-AUC is average precision.

| Model | Threshold | Precision | Recall | F1 | PR-AUC | Confusion matrix |
|---|---:|---:|---:|---:|---:|---|
| Gradient boosting | 0.2121 | 52.46% | 84.21% | 64.65% | 71.32% | [[250,58],[12,64]] |
| Isolation forest | 0.5256 | 45.24% | 75.00% | 56.44% | 42.87% | [[239,69],[19,57]] |
| Written rules | 50.0 | 28.73% | 68.42% | 40.47% | 28.84% | [[179,129],[24,52]] |

These are synthetic-benchmark results. The supplied case has an organizer narrative and bank-action references. Independent real-world classifier performance remains unmeasured.

## NCRP attribution comparison

| FIFO input | Exact parent/amount groups | Gross action overlaps |
|---|---:|---:|
| Statements only | 17 / 168 | 102 / 167 |
| Statements with gross NCRP corroboration | 17 / 168 | 117 / 167 |

For the corroborated run, 77 reference groups had the same action and parent with a different disputed share. Another 10 shared the action under a different parent, 46 were absent from the attributed trail, and 18 had outbound reported shares that exceeded an observed parent credit. The comparison supplied with the submission lists each group, observed limits, alternative parents and available evidence. It preserves discrepancies from different allocation assumptions, missing source legs and parent credit constraints. The private judging rubric, reference files and format remain outstanding.

## Verification environment

All 21 tests passed with the supplied case integration enabled. Chromium exercised the desktop and mobile workspace, statement upload and pagination, risk and trail views, search, graph filters, simulated review and both report responses. The browser test used an in-process WSGI transport because the host sandbox blocks loopback requests. PDF pages were rendered and the XLSX was reopened with 16 worksheets. The Dockerfile and GitHub Actions workflow are included. A Docker engine and hosted CI run were unavailable on the local verification host.
