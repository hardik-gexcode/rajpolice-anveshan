# Anveshan PS05 requirements

Sources are the PS05 brief, archive README and evidence files, 20-slide action plan and speaker notes, HTML prototype, and wireframes. The brief defines scope. The prototype and wireframes guide interaction. Their ₹4,85,000 demo and figures describe a different case. The supplied sample has three complaints with 17 reported transactions and ₹9,95,000 total reported loss. The archive contains 13 statements, four NCRP exports, passive snapshots, simulated lawful responses and four draft templates.

| ID | Scope | Acceptance criteria | Implementation |
|---|---|---|---|
| M1 | Must-have | Import Excel, CSV, text PDF and scanned bank PDF. Normalize date/time, debit/credit, amount, balance, counterparty, account, UTR and narration. Preserve source row/page and precision. Check running and closing balances. | src/anveshan/ingest.py, ocr.py, types.py |
| M2 | Must-have | Flag rapid pass-through, many unrelated small credits, round layering, dormant activity and repeated counterparties. Show account score, band, triggered evidence and precision limitations. | risk.py, config.json, web/ |
| M3 | Must-have | Interactive UTR-to-hop money trail with related accounts, counterparties, dates, amounts, exits and held/residual funds. | transfers.py, trace.py, web/ |
| M4 | Must-have | Lookup sample domains and IPs in supplied snapshots. Show registration/expiry, registrar/reseller where supplied, A/AAAA/MX/NS/TXT/CNAME, certificate and subdomain evidence. | infra.py, web/ |
| M5 | Must-have | Show IPv4/IPv6 ownership, ASN, ISP/provider, region, reverse DNS and VPN/proxy/Tor indicators where present. Treat shared IPs and geolocation as indicative. | infra.py, web/ |
| M6 | Expected feature | Normalize IST/UTC, preserve date-only precision, compare time windows with past DNS and provider records, and handle shared or dynamic IPs. | types.py, ingest.py, infra.py |
| M7 | Expected feature | Connect domains, subdomains, IPs, NS, registrars, providers, phones, UPI IDs, bank accounts and UTRs with cited relationship types. | infra.py, service.py, web/ |
| M8 | Must-have / expected | Searchable case desk, combined timeline and filterable graph, source references, combined PDF and native Excel report. | service.py, report.py, web/ |
| G1 | Good-to-have | Find cross-case shared accounts and infrastructure, with distinction between shared evidence and inferred connection. | service.py, infra.py, web/ |
| G2 | Good-to-have | Draft bank, registrar, hosting and ISP requests with identifiers, exact time/zone when known, source context and qualified officer review. | requests.py, web/ |
| G3 | Good-to-have | Passive historical DNS/IP/CT analysis with time windows and SAN pivots. Historical allocation requires source records. | infra.py |
| O1 | Out of scope | Real bank access and account freezes. Report recoverability and prepare drafts only. | requests.py, server.py |
| O2 | Out of scope | Unauthorized subscriber/login/KYC retrieval. Segregate supplied simulated replies from passive data. | infra.py, server.py |
| O3 | Out of scope | Active scanning or probing of third-party systems. Sample indicators remain offline. | infra.py, Dockerfile |
| O4 | Data restriction | Hackathon sample remains private to the event. Use public or self-made synthetic data for model tests. Exclude real personal data. | data/README.md, .gitignore, .dockerignore |
| P1 | Team design | Nine rules, FIFO/LIFO/pro-rata, per-account dwell and hold-first ranges, evidence graph, review drafts and SHA-256 evidence chain. | risk.py, trace.py, service.py, evidence.py, web/ |
| P2 | Team design | Officer interface with home, case desk, statements, risk, money, infrastructure, joint graph, requests and reports. | web/, server.py |
| P3 | Team design | Restricted analyst/reviewer access where configured, review-before-export and audit of application actions. Evidence index supports officer review. | server.py, evidence.py |
| D1 | User deliverable | Clean repo, test suite, ignored data, an evaluation notebook, docs, config, dependencies, license, Docker, Make and CI. | repository root |
| D2 | User deliverable | Deterministic baseline, anomaly detector, rules, graph features, chronological fit/validation/test and threshold selection using validation only. | ml.py, synthetic.py, config.json |
| D3 | User deliverable | One command to write predictions. Configurable answer-key adapter and per-item comparison with an independent reference. | cli.py, judge.py, docs/EVALUATION.md |
| D4 | User deliverable | Held-out P/R/F1/PR-AUC/confusion matrix and a requirement/evidence checklist. Inspect every available discrepancy. | docs/RESULTS.md, docs/CHECKLIST.md |

## Sample difficulty matrix

| Area | Easy | Medium | Hard | Modules |
|---|---|---|---|---|
| Parsing | Excel and CSV | Text PDFs, date-only records, PNB credit balances, truncated SBI narrations | Scanned BoB OCR and mixed numeric/alphanumeric UTRs | ingest.py, ocr.py, transfers.py |
| Mule detection | Rapid first-layer activity | Round amounts at second layer | Dormancy, cross-case convergence, store and exporter controls | risk.py, ml.py |
| Money | V1 through first and second layers | Fan-out and fan-in | Mixed lots, per-victim FIFO attribution, ATM, cheque, crypto P2P and unobserved jeweller | transfers.py, trace.py |
| Infrastructure | Complaint RDAP and DNS | CDN versus historical, admin, MX/SPF and CT leads | Unreported domain discovery, timezone alignment, no attribution behind CGNAT without source port | infra.py |
| NCRP | Account, UTR and transfer rows | Bank header and money/time variations, fan-out and cross-case acknowledgements | Exit sheets, administrative statuses and disputed amounts as an independent comparison | ncrp.py, judge.py |

## Missing judge material

The archive documents a **judges-only directory named `99_answer_key/`**. It lists deliverable categories but gives no filenames, column headers or scoring tolerances for those files. No official numeric judging rubric or 99-item list was supplied. A README description of answer-key contents is not a formatting contract. Exact private-key matching requires the judge's schema and key. The supplied NCRP export has its own documented schema and bank-reported attribution.
