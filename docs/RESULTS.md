# Verification results

## Live workspace and precision-first queue

On 464 fresh synthetic accounts generated with seed 51723, the precision-first threshold scored **96.15% precision**, **30.49% recall**, **46.30% F1**, and **74.80% PR-AUC**. It produced 25 true positives and one false positive, and missed 57 positives. The same frozen model's standard threshold produced **49.36% precision**, **93.90% recall**, and **64.71% F1**. The ranking is identical for the two thresholds, so PR-AUC is shared. The validation threshold achieved 95% precision with 20 referrals before the fresh holdout was scored. These are synthetic results. Actual investigation accuracy requires independent labels from representative cases.

## Workspace and model update

The same workspace now exports as a self-contained HTML file. Chromium opened the file directly with network requests blocked and exercised all six chart ranges, keyboard point inspection, both chart measures, statement pagination, graph filtering, tracing, drafts and PDF/XLSX downloads. The connected browser test also exercised statement upload and restricted simulated review through WSGI.

On a local synthetic test of 3,600 events, the account rule pass dropped from 0.503 seconds to 0.008 seconds at the median of three runs. The existing rule evidence and feature prefix matched. This timing covers the rule pass in isolation. The server now caches and compresses the case payload.

The revised model adds five timing and counterparty features and chooses tree depth and threshold on validation only. The table compares both models on the same 464 newly held-out synthetic accounts. The higher-recall model also raises PR-AUC and makes more false-positive referrals. Real-world performance and 99% correctness remain unverified.

| Model | Precision | Recall | F1 | PR-AUC | Confusion matrix |
|---|---:|---:|---:|---:|---|
| Revised gradient boosting | 43.37% | 86.75% | 57.83% | 69.68% | [[287,94],[11,72]] |
| Frozen original gradient boosting | 45.75% | 84.34% | 59.32% | 68.63% | [[298,83],[13,70]] |
| Revised isolation forest | 39.29% | 79.52% | 52.59% | 47.37% | [[279,102],[17,66]] |
| Written rules | 22.61% | 54.22% | 31.91% | 26.15% | [[227,154],[38,45]] |

The full values, thresholds and time blocks are in [synthetic-metrics-v2.json](synthetic-metrics-v2.json). Current training is reproducible with `python -m anveshan train --previous models/synthetic-v1.json --output artifacts/model.json --metrics artifacts/metrics.json`.

## Supplied PS05 bundle

- Parsed **13 statements and 3,657 transactions** across seven banks. The scanned Bank of Baroda PDF contributed **238 rows**. All provided statements reconciled after matching opening/running balances and checking adjacent posting days. OCR-corrected rows retain an OCR reconciliation label.
- Verified all **17 reported UTRs** as statement debits across three complaints. Each method conserved **₹9,95,000** per run. Conservation checks ledger accounting. It does not measure recovery or reference accuracy.
- Detected ATM, cheque, crypto P2P, unobserved merchant and return-to-victim movements. The reported kirana and exporter controls each scored 25/100, below the configured medium-risk threshold of 40.
- Found six accounts shared across complaint trails. A certificate SAN pivot discovered an unreported domain and linked two complaint namespaces through a shared IP lead. Simulated records provide a separate case-review view and require the IP, valid source port and time or explicit session interval before an allocation is linked.
- Ran the `predict` command directly on the supplied ZIP. Repeated training regenerated the bundled model and metrics byte-for-byte.

## Initial held-out benchmark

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

All 23 Windows tests passed with case integration enabled. The suite covers parser formats, report artifacts, portable export, evaluator behavior, model threshold selection and access control. The connected browser test used an in-process WSGI transport because the host sandbox blocks loopback requests. The Dockerfile and GitHub Actions workflow are included. A Docker engine and hosted CI run were unavailable on the local verification host.
