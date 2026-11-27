# Anveshan

An offline PS05 investigation workspace for Team AgniBytes. It normalizes bank statements, scores mule patterns with transaction evidence, traces reported UTRs under three accounting methods and links financial activity to passive infrastructure records.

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
