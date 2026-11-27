# Submission checklist

| Requirement | Evidence |
|---|---|
| M1. Statement normalization and reconciliation | `ingest.py`, `ocr.py`, Statements tab, and the supplied-bundle integration test. Covers PDF, XLSX, PNB CSV and BoB OCR, with original file and row/page provenance. Wallet CSV schema is documented in data/README. |
| M2. Explainable mule patterns | Nine named, weighted rules in `risk.py` and `config.json`. The risk board expands source evidence. The two synthetic controls stay below the review threshold. |
| M3. Money trail | `transfers.py`, `trace.py`, graph and hop table. Tests cover three attribution rules, ambiguity, recoveries and conserved paise. |
| M4. Domain, DNS, CT and subdomains | `infra.py` and Infrastructure tab show the offline snapshot, registration/expiry, registrar, DNS records, certificate SANs and subdomains. |
| M5. IP and hosting | IP intelligence table, report and evidence edges show available IPv4/IPv6, ASN, provider, region, reverse DNS and anonymity indicators. |
| M6. Time correlation | `types.py`, `infra.py` and payment-window tables. Recorded clock precision is preserved. The CGNAT test covers missing ports and timing mismatches. |
| M7. Relationship discovery | Money, bridge, infrastructure, cross-case and pending layers in Joint Graph. The table and source refs document shared accounts and inferred service links. |
| M8. Workspace and reports | Search, case selector, statement upload preview, graph interaction, reviewed PDF and native XLSX with a SHA-256 exhibit index. |
| G1. Cross-case links | Six accounts in multiple traces and an infrastructure lead joining two complaint namespaces via a shared certificate/IP pivot. |
| G2. Lawful drafts | Bank, registrar and host drafts from case evidence, plus ISP drafts from reviewer-enabled simulated logs with an IP, port and exact timestamp. |
| G3. Historical data and CT | Passive DNS history and CT SAN analysis, including the unreported domain pivot. Historical provider attribution depends on the supplied records. |
| O1. Bank access and account freezes | The UI exports request drafts and estimated balances. The service exposes no bank integration or account action. |
| O2. Non-public records | Simulated responses are separately loaded and reviewer-gated. Public API and exports use passive records. |
| O3. Active scanning | The case engine resolves indicators from the local evidence bundle. It has no probe or scanner. |
| O4. Data handling | Organizer evidence, generated case output and judge reference are excluded from the source package and Docker context. |
| P1. Team analysis extensions | FIFO/LIFO/pro rata, dwell time when clocks support it, recoverability windows, evidence chain and electronic-record certification worksheet. |
| P2. Officer workspace | All nine prototype views, dependency-free front-end, source-backed reports. |
| P3. Review and access | Reviewer confirmation, short-lived signed export ticket, analyst/reviewer credentials for network deployment and server audit. |
| D1. Repository and deployment | Source, tests, notebook, config, dependency pins, data instructions, Dockerfile, Makefile, CI workflow and MIT license. |
| D2. Reproducible benchmark | Seeded gradient boosting and isolation forest plus written-rule baseline. Case-disjoint chronological blocks and validation-selected thresholds. |
| D3. Prediction and scoring | CLI accepts directory or ZIP. JSON/CSV/XLSX bindings include multi-file output. Strict independent per-item comparison is covered by tests. Actual judge-format verification awaits the private schema and reference. |
| D4. Result evidence | RESULTS.md, machine-readable synthetic metrics and separate sample verification bundle. The official rubric and reference were unavailable. |

The requirements matrix lists each easy, medium and hard task with its implementing module. The synthetic holdout and the bank-reference comparison answer different evaluation questions. See [RESULTS.md](RESULTS.md).
