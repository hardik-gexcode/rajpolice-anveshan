# Local data

Extract the supplied PS05 archive here so `data/PS05_demo_data/01_bank_statements` and `data/PS05_demo_data/02_complaints` exist. You can pass any other case directory with `--input`. The supplied data are restricted to the hackathon and are ignored by Git and Docker. Keep generated reports and prediction files under ignored `artifacts/`. Keep the official judges' files outside the case bundle and pass them only to `evaluate`.

A case directory can include `05_infrastructure` for offline snapshots, `06_lawful_responses_SIMULATED` for restricted training exhibits and `07_request_templates` for source references. Use authorized synthetic or approved non-personal data. Put new layout mappings in the parser together with a minimal test fixture.

The CLI also accepts the organizer's ZIP directly. It opens one case root and reads supported evidence directories. Statement layouts include the seven supplied bank formats and a wallet CSV with `account,timestamp,direction,amount,balance,counterparty` plus optional `reference`, `utr` and `narration`. Wallet timestamps default to UTC if the export omits an offset.
