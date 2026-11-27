# Evaluation

`99_answer_key/` is the archive's documented name for a judges-only directory. The archive supplies categories for the key, but no official schema, rubric, item identifiers or tolerances. The included adapter and comparison specs demonstrate the interface.

```sh
python -m anveshan predict --input data/PS05_demo_data --model models/synthetic.json --output artifacts/predictions.json
python -m anveshan predict --input data/PS05_demo_data --output artifacts/predictions.xlsx --adapter docs/judge-adapter.example.json
python -m anveshan evaluate --predictions artifacts/predictions.xlsx --key /path/to/independent-key.xlsx --spec docs/judge-evaluation.example.json --output artifacts/key-comparison.json --fail-on-difference
python -m anveshan verify-sample --input data/PS05_demo_data --statements-only --output artifacts/ncrp-statement-only.json
python -m anveshan verify-sample --input data/PS05_demo_data --output artifacts/ncrp-with-gross.json
```

Default JSON uses paise as integers and timestamp offsets. It contains FIFO edges, per-UTR conservation summaries, account scores and signal evidence, complaint-to-UTR mapping, cross-case links and findings. An adapter supports JSON, CSV or XLSX, a source array, a target table name and explicit field mapping. Each field can use a dotted path, a constant, conversion to rupees or a flag-code array. The scorer joins on configured key fields, compares the selected columns and reports one row per expected item, plus unexpected keys. Specify numeric tolerances per field only when the judge defines them. A duplicate join key is marked ambiguous.

To write a multi-file submission, use a top-level `{"format":"directory","files":[...]}` adapter. Give each file object its relative `file` name, format and table mapping. Each evaluation table may name an `answer_file` or `prediction_file` inside the respective directory.

The two available NCRP checks report comparisons against the bank action export. The statements-only check excludes all NCRP information from prediction. The second check allows corroboration using gross transfer times, destinations and fully matched cash-action groups. Both exclude disputed amounts from prediction. NCRP is an observed reference with its own reporting and lot-allocation conventions. ATM and cheque observations are grouped by IST day to account for statement time granularity. The output lists expected shares, computed shares, alternative parent lots, balance constraints and evidence references per group.

## Model benchmark

The included model was trained on independent synthetic case groups generated with a fixed seed. The feature set includes volumes, counterparties, transaction timing, observed graph degrees and written rule signals. No account ID, name, complaint identifier, answer key, or NCRP disputed label is a feature. The generated benchmark deliberately overlaps legitimate and mule behaviors. The train/validation/test blocks are chronological and case-disjoint. Thresholds maximize validation F1, preferring higher precision and then a higher threshold on ties. PR-AUC is reported as average precision. The confusion matrix order is `[[TN, FP], [FN, TP]]`.

On new data, record the decision timestamp when constructing as-of features and hold out future case groups. Recalibrate thresholds using approved representative labels before deployment as an operational triage system. The bundled model score is an uncalibrated similarity to the synthetic training benchmark.
