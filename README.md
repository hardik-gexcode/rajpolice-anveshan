# Anveshan

An offline PS05 investigation workspace for Team AgniBytes. It normalizes bank statements, scores mule patterns with transaction evidence, traces reported UTRs under three accounting methods and links financial activity to passive infrastructure records.

## Open the live workspace

On Windows, install with `python -m pip install -e .`, then double-click `Start-Anveshan.cmd` or drop the organizer's ZIP onto it. When the console reports readiness, open `http://127.0.0.1:8000/`. Keep the console running. The workspace's **Case intake** screen imports a new PS05 ZIP and lets a reviewer reopen saved cases. **Model validation** shows the precision-first and standard queues. The Windows launcher listens only on loopback.

For a quick synthetic check, choose UTR `999888777111` after importing the separate test ZIP. It records ₹25,000 from account `1000000001` to `1000000002`, then ₹20,000 onward to `1000000003`. The original organizer sample has UTR `626114130614` for ₹50,000 and infrastructure pivot `fintrade-max.com`.

Case intake stores normalized evidence and routing receipts in `data/cases/anveshan.sqlite3` by default. Set `--case-store` or `ANVESHAN_CASE_STORE` to choose a private persistent directory. Older JSON cases remain readable and migrate when opened. Server deployment uses the configured reviewer credential for case intake and case selection.

### Run without internet

Install the Python dependencies once and keep a local copy of the case ZIP. OCR for scanned statements needs Windows OCR or an installed Tesseract language pack. Then start the local server with `Start-Anveshan.cmd` and open `http://127.0.0.1:8000/` while disconnected. File intake, traces and reports run on your computer. DNS, IP and certificate views show the supplied snapshots.

Use the top-bar language switch for English or Hindi controls. Source exhibit text stays in its original language. In **Money trail**, select a hop layer and optionally an account. Choose **Vertical** or **Landscape** to change the graph. In **Lawful requests**, open **Edit notice** or **New notice**, edit the fields, select evidence items, then choose **Print / Save as PDF**. On Chrome or Edge select **Save as PDF** in the print destination. The notice editor retains changes while the current portal tab is open. Notices use the **CYBER CRIME DEPARTMENT** header and a draft marker for officer review.

### Notice PDF and email shortcuts

On a notice card, **Save PDF** opens the browser's Save as PDF dialog using the prefilled notice or your current edits. **Email notice** opens a draft with editable To, CC, subject, and body. Add a bank name and verified email to populate that browser's CC dropdown. You can also type an address directly. Bank email addresses are entered by the operator.

On Windows, the local portal can use an existing signed-in **classic Outlook** profile. Start the portal normally. If classic Outlook is registered, **Send email** submits through its default account. Outlook may request approval and may queue the message in its Outbox. If classic Outlook is unavailable, **Open mail app** opens a draft in the registered mail client.

To enable direct send on Windows, start the local portal from PowerShell with mail setup. Enter the SMTP details from your authorized mail provider at the prompts. The password stays in the Python process for this server session.

```powershell
.\Start-Anveshan.cmd .\judge-demo\Anveshan_Test_Case.zip --configure-mail
```

**Open mail app** hands off the draft for review in your mail client. For **Send email** within Anveshan, configure an authorized SMTP relay that supports implicit TLS. Set `ANVESHAN_SMTP_HOST`, `ANVESHAN_SMTP_USER`, and `ANVESHAN_SMTP_PASSWORD` in the server process environment before starting it. `ANVESHAN_SMTP_PORT` defaults to 465 and `ANVESHAN_SMTP_FROM` defaults to the configured user. Keep credentials outside the repository. The reviewer confirms the recipients and authorization before sending. The form accepts an optional saved PDF attachment up to 2 MB. Relay acceptance is a submission result. Actual mailbox delivery depends on the mail provider. PDF creation works offline; email delivery needs a connection to the mail service.

## Open the sample in a browser

Double-click the separate release file **Anveshan_PS05_Demo.html**. It contains its styles, scripts, normalized sample evidence and report downloads. For a new organizer-supplied bundle, generate another portable viewer after local setup:

```sh
python -m anveshan export-html --input data/PS05_demo_data --model models/synthetic.json --output artifacts/Anveshan_PS05_Demo.html
```

Open the generated file in a current browser. It supports case search, the activity chart, both graphs, tracing controls, statement rows and report downloads. Raw document ingestion, upload preview and reviewer-only simulated exhibits run in the full workspace below. Keep the portable demo with the hackathon materials. Publish the source ZIP separately.

## Start the full workspace

Requires Python 3.12 or newer. For scanned PDFs install Tesseract English on Linux. On Windows, Anveshan can use local Windows English OCR.

```sh
python -m pip install -e .
python -m anveshan serve --input data/PS05_demo_data --model models/synthetic.json
```

Extract the organizer's archive as described in [data/README.md](data/README.md), or pass the ZIP as `--input` to a CLI command. Open `http://127.0.0.1:8000`. The default case desk shows all supplied complaints. Use the top selector to focus a complaint. The Statements tab accepts local upload previews. Export uses the Report tab and a reviewer confirmation. Use `--simulated` to load the separately gated supplied SIMULATED responses for the demo.

```sh
python -m unittest discover -s tests -v
python -m anveshan predict --input data/PS05_demo_data --output artifacts/predictions.json
python -m anveshan analyze --input data/PS05_demo_data --model models/synthetic.json --reports --output artifacts/analysis
python -m anveshan train --output artifacts/model.json --metrics artifacts/metrics.json
```

See the [evaluation workflow](docs/EVALUATION.md), [results](docs/RESULTS.md) and [requirements](REQUIREMENTS.md). All CLI paths accept absolute or relative values. Pass `--config` before the command to supply different settings.

The case desk chart uses reported payments or the selected method's attributed movements, with H, D, W, M, 3M and Y ranges anchored to recorded activity. Point values are available by pointer or keyboard. The revised model prioritizes recall. The frozen original model is available at `models/synthetic-v1.json` for a more conservative triage option and reproducible comparison.

Reproduce the precision-first policy with `python -m anveshan evaluate-precision --model models/synthetic.json --output artifacts/precision-evaluation.json`. The frozen threshold was selected on validation and then evaluated on a fresh synthetic cohort. See the held-out counts before choosing a queue.

## Architecture

```mermaid
flowchart LR
    A[Bank statements] --> B[Normalization and reconciliation]
    C[Complaint UTRs] --> D[Evidence-linked transfer ledger]
    B --> D
    N[NCRP gross observations] --> D
    D --> E[Rules and model triage]
    D --> F[FIFO, LIFO and pro rata]
    G[Passive snapshots] --> H[Infrastructure and time correlation]
    E --> I[Case desk and reports]
    F --> I
    H --> I
    F --> J[Prediction command]
    J --> K[Independent evaluator]
    L[Private judge reference] --> K
```

## Container deployment

```sh
docker build -t anveshan .
docker run --rm -p 127.0.0.1:8000:8000 \
  --mount type=bind,src=/absolute/path/to/PS05_demo_data,dst=/case,readonly \
  --mount type=volume,src=anveshan-audit,dst=/audit \
  --env-file /absolute/path/to/anveshan.env anveshan
```

Set distinct `ANVESHAN_ANALYST_PASSWORD` and `ANVESHAN_REVIEWER_PASSWORD` values in the private environment file. The Basic Auth usernames are `analyst` and `reviewer`. Use an HTTPS reverse proxy for a network deployment. Set `ANVESHAN_REVIEW_SECRET` for shared review tickets if you change to a multi-worker configuration. Container startup loads and indexes supplied exhibits before serving. Use read-only case mounts and a writable audit volume. The container accepts case data at runtime.

The software is released under MIT. Organizer-provided data and third-party input files retain their source terms. Case results are for investigator review. Organizer scope limits use to synthetic or approved non-personal data.
### Review selected accounts from NCRP exports

Keep the evidence and the private account list outside the release ZIP. Make a CSV with an `account_id` column and optional `reported_layer`. Point `--evidence` to the folder containing the extracted XLSX and complaint CSV files.

```powershell
python -m anveshan review-accounts --evidence D:\data --accounts data\pending-account-leads.csv --output data\account-review.json
.\Start-Anveshan.cmd .\judge-demo\Anveshan_Test_Case.zip --account-review .\data\account-review.json
```

Open **Mule risk → Selected account review** in the default workspace. The review keeps source row references and separates the reported destination layer from the layer shown on a later action. Priority review requires an exact intermediary account and UTR match within the same acknowledgement, with chronologically consistent timestamps inside the configured rapid window. Review export matches are not a reconciled bank-statement risk score.

Provisional points apply the configured RAPID and FANOUT weights to chronologically linked export transfers. Each rule contributes at most once. The table displays these points alongside the full rule scores for accounts with bank statements and identifies the evidence basis for each row.

On Windows, append `--open-browser` to the launcher command to open the local portal when the server binds. Keep its console open while using the portal. An offline viewer generated with `export-html --account-review` includes the review and the analyzed case. It is a private file containing evidence.
