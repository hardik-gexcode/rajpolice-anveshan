import argparse
import csv
import json
from pathlib import Path
import sys

from .archive import case_folder
from .judge import atomic_json, compare, compare_ncrp, prediction, write_predictions
from .ml import fit_and_evaluate
from .ncrp import read_ncrp
from .report import report_excel, report_pdf
from .service import config_at, load_case

def _arguments():
    parser = argparse.ArgumentParser(prog="anveshan", description="Offline PS05 investigation and evaluation")
    parser.add_argument("--config", default="config.json")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("predict", "analyze", "serve", "verify-sample", "export-html"):
        command = commands.add_parser(name)
        command.add_argument("--input", required=True, type=Path)
        command.add_argument("--model", type=Path)
        command.add_argument("--statements-only", action="store_true",
                             help="Exclude all NCRP corroboration from prediction.")
        if name != "serve":
            command.add_argument("--output", required=True, type=Path)
        if name in ("analyze", "serve"):
            command.add_argument("--simulated", action="store_true", help="Include supplied simulated responses in restricted review.")
        if name == "predict":
            command.add_argument("--adapter", type=Path)
        if name == "analyze":
            command.add_argument("--reports", action="store_true")
        if name in ("serve", "export-html"):
            command.add_argument("--account-review", type=Path, help="Show an account evidence review in this workspace.")
        if name == "serve":
            command.add_argument("--host", default="127.0.0.1")
            command.add_argument("--open-browser", action="store_true", help="Open a browser after the local server binds.")
            command.add_argument("--configure-mail", action="store_true",
                                 help="Prompt for SMTP settings for this server session.")
            command.add_argument("--port", type=int, default=8000)
            command.add_argument("--audit", default="data/audit.jsonl")
            command.add_argument("--case-store", type=Path, default=Path("data/cases"))
    train = commands.add_parser("train")
    train.add_argument("--output", required=True, type=Path)
    train.add_argument("--metrics", required=True, type=Path)
    train.add_argument("--previous", type=Path, help="Score a frozen legacy model on the same held-out cases.")
    train.add_argument("--labeled-features", type=Path,
                       help="Optional JSON rows with case, as_of, features, label. Use synthetic or approved non-personal data.")
    evaluate = commands.add_parser("evaluate")
    evaluate.add_argument("--predictions", type=Path, required=True)
    evaluate.add_argument("--key", type=Path, required=True)
    evaluate.add_argument("--spec", type=Path, required=True)
    evaluate.add_argument("--output", type=Path, required=True)
    evaluate.add_argument("--fail-on-difference", action="store_true")
    precision = commands.add_parser("evaluate-precision")
    precision.add_argument("--model", required=True, type=Path)
    precision.add_argument("--output", required=True, type=Path)
    precision.add_argument("--updated-model", type=Path)
    review = commands.add_parser("review-accounts", help="Find selected IDs in NCRP XLSX and complaint CSV exports.")
    review.add_argument("--evidence", type=Path, required=True)
    review.add_argument("--accounts", type=Path, required=True, help="CSV with account_id and optional reported_layer.")
    review.add_argument("--output", type=Path, required=True)
    return parser.parse_args()

def main():
    args = _arguments()
    if args.command == "evaluate":
        result = compare(args.predictions, args.key, config_at(args.spec))
        atomic_json(args.output, result)
        print(f"Matched {result['match']} / {result['expected_items']} reference items; {result['unexpected']} extras.")
        return int(args.fail_on_difference and (result["match"] != result["expected_items"] or result["unexpected"]))
    config = config_at(args.config)
    if args.command == "review-accounts":
        from .account_review import review_accounts
        with args.accounts.open(encoding="utf-8-sig", newline="") as handle:
            rows = csv.DictReader(handle)
            if "account_id" not in (rows.fieldnames or []):
                raise ValueError("The account list needs an account_id column.")
            accounts = {row["account_id"].strip(): (row.get("reported_layer") or "").strip()
                        for row in rows if row["account_id"]}
        result = review_accounts(args.evidence, accounts, config["rules"]["rapid_minutes"])
        atomic_json(args.output, result)
        print(f"Reviewed {len(accounts)} accounts. Scanned {sum(result['files_scanned'].values())} files and skipped {len(result['files_skipped'])}.")
        return 0
    if args.command == "evaluate-precision":
        from .precision import assess
        model = config_at(args.model)
        result = assess(config, model)
        atomic_json(args.output, result)
        if args.updated_model:
            atomic_json(args.updated_model, model | {"precision_evaluation": result})
        print(f"Held-out precision: {result['precision_first']['precision']:.2%}")
        return 0
    if args.command == "train":
        model, results = fit_and_evaluate(config, config_at(args.labeled_features) if args.labeled_features else None,
                                          config_at(args.previous) if args.previous else None)
        atomic_json(args.output, model)
        atomic_json(args.metrics, results)
        print(f"Evaluated {results['split']['test']['accounts']} untouched test accounts.")
        return 0
    model = config_at(args.model) if args.model else None
    if args.command == "serve" and args.configure_mail:
        from .notice_mail import prompt_settings
        prompt_settings()
    if args.command in {"serve", "export-html"}:
        print("Loading evidence and reconciling statements. Scanned exhibits may take a moment.", flush=True)
    with case_folder(args.input, include_simulated=getattr(args, "simulated", False)) as source:
        case, statements = load_case(source, config, model, simulated=getattr(args, "simulated", False),
                                     use_ncrp=not args.statements_only)
        if args.command == "verify-sample":
            observations = read_ncrp(source / "02_complaints" / "ncrp_money_trail_exports", attribution=True)
    if args.command in ("serve", "export-html") and args.account_review:
        review = config_at(args.account_review)
        if not isinstance(review, dict) or not isinstance(review.get("accounts"), list):
            raise ValueError("Choose a JSON report written by review-accounts.")
        case["account_review"] = review
    if args.command == "predict":
        write_predictions(prediction(case), args.output, config_at(args.adapter) if args.adapter else None)
    elif args.command == "verify-sample":
        result = compare_ncrp(case, observations)
        result["prediction_uses_ncrp_gross"] = not args.statements_only
        atomic_json(args.output, result)
        print(f"Compared {result['expected_groups']} NCRP action groups with FIFO attribution.")
    elif args.command == "export-html":
        from .portable import write_workspace
        write_workspace(args.output, case, statements)
        print(f"Open {args.output.resolve()} directly in your browser.")
    elif args.command == "analyze":
        args.output.mkdir(parents=True, exist_ok=True)
        atomic_json(args.output / "case.json", {key: value for key, value in case.items() if key != "restricted"})
        if args.simulated:
            atomic_json(args.output / "SIMULATED-restricted.json", case["restricted"])
        if args.reports:
            (args.output / "report.pdf").write_bytes(report_pdf(case))
            (args.output / "report.xlsx").write_bytes(report_excel(case))
    else:
        from .server import serve
        from .case_store import CaseStore
        serve(case, statements, args.host, args.port, audit_path=args.audit,
              case_store=CaseStore(args.case_store, config, model), open_browser=args.open_browser)
    if args.command in {"analyze", "predict"}:
        summary = case["summary"]
        print(f"Imported {len(statements)} statements and verified {summary['verified_roots']} / "
              f"{summary['reported_roots']} requested UTRs.")
    return 0

def entrypoint():
    try:
        return main()
    except (ValueError, OSError, KeyError) as error:
        print(f"Anveshan: {error}", file=sys.stderr)
        return 2
