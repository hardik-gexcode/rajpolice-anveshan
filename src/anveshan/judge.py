"""Prediction shaping and read-only comparison against a supplied reference."""
from collections import defaultdict
import csv
import json
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from openpyxl import load_workbook

from .types import IST

def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8", newline="\n") as handle:
            temporary = Path(handle.name)
            json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
        temporary.replace(path)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()

def prediction(case):
    rule = case["trails"]["FIFO"]
    return {"metadata": {"schema_version": 1, "attribution_rule": "FIFO",
                         "ncrp_gross_observations": case["ncrp_observation_count"]},
            "edges": rule["edges"], "victim_utr_trails": rule["roots"],
            "account_risk": [{key: row[key] for key in ("account", "score", "band", "flagged", "signals", "ml") if key in row}
                             for row in case["risk"]],
            "ack_map": case["claims"], "cross_case": case["cross_case"],
            "findings": {"passive_pivots": case["infrastructure"]["pivots"],
                         "shared_infrastructure": case["shared_infrastructure"],
                         "summary": case["summary"], "diagnostics": case["transfer_diagnostics"]}}

def _field(row, path):
    value = row
    for key in path.split("."):
        value = value.get(key) if isinstance(value, dict) else None
    return value

def _adapt_rows(data, spec):
    values = _field(data, spec["source"])
    if not isinstance(values, list):
        raise ValueError(f"Expected rows at {spec['source']}")
    mappings = spec.get("fields", {})
    def convert(row, expr):
        if isinstance(expr, str):
            return _field(row, expr)
        if "constant" in expr:
            return expr["constant"]
        value = _field(row, expr["from"])
        operation = expr.get("convert")
        if operation == "paise_to_rupees" and value is not None:
            return int(value) / 100
        if operation == "signal_names" and value is not None:
            return sorted(value_row["code"] for value_row in value)
        return value
    return [{name: convert(row, expr) for name, expr in mappings.items()} for row in values] if mappings else values

def write_predictions(data, path, adapter=None):
    path = Path(path)
    if adapter is None:
        if path.suffix.lower() != ".json":
            raise ValueError("Default predictions use a .json file.")
        atomic_json(path, data)
        return
    fmt = adapter.get("format", path.suffix.lower()[1:])
    if fmt == "directory":
        for file in adapter["files"]:
            target = _under(path, file["file"])
            write_predictions(data, target, {key: value for key, value in file.items() if key != "file"})
        return
    groups = adapter["tables"]
    if fmt != path.suffix.lower()[1:]:
        raise ValueError("Output extension must match the configured adapter format.")
    tables = {spec["name"]: _adapt_rows(data, spec) for spec in groups}
    if fmt == "json":
        atomic_json(path, next(iter(tables.values())) if adapter.get("root_list") else tables)
    elif fmt == "csv" and len(tables) == 1:
        name, rows = next(iter(tables.items()))
        headings = list(groups[0].get("fields", {})) or (list(rows[0]) if rows else [])
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=headings)
            writer.writeheader()
            writer.writerows(rows)
    elif fmt == "xlsx":
        from .report import workbook_bytes
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(workbook_bytes(tables, {item["name"]: list(item.get("fields", {})) for item in groups}))
    else:
        raise ValueError("Use JSON, XLSX or single-table CSV.")

def _read(path, table):
    path = Path(path)
    if path.suffix.lower() == ".json":
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return _field(data, table) if table else data
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))
    if path.suffix.lower() == ".xlsx":
        workbook = load_workbook(path, read_only=True, data_only=True, keep_links=False)
        try:
            sheet = workbook[table] if table else workbook.active
            iterator = iter(sheet.values)
            headers = next(iterator, ())
            return [dict(zip(headers, row)) for row in iterator if any(value is not None for value in row)]
        finally:
            workbook.close()
    raise ValueError("Evaluation accepts JSON, CSV and XLSX reference files.")

def _under(base, child):
    root = Path(base).resolve()
    resolved = (root / child).resolve()
    if not resolved.is_relative_to(root) or resolved == root:
        raise ValueError("Adapter filenames must be inside their directory.")
    return resolved

def _equal(expected, found, tolerance):
    if tolerance is not None:
        from decimal import Decimal, InvalidOperation
        try:
            return abs(Decimal(str(expected)) - Decimal(str(found))) <= Decimal(str(tolerance))
        except InvalidOperation:
            return False
    return expected == found

def compare(predictions, answer, spec):
    if Path(predictions).resolve() == Path(answer).resolve():
        raise ValueError("Supply independent predictions and reference files.")
    items = []
    details = []
    for group in spec["tables"]:
        keys, columns = group["keys"], group["columns"]
        key_file = _under(answer, group["answer_file"]) if group.get("answer_file") else answer
        prediction_file = _under(predictions, group["prediction_file"]) if group.get("prediction_file") else predictions
        if Path(key_file).resolve() == Path(prediction_file).resolve():
            raise ValueError("Supply independent predictions and reference files.")
        expected = _read(key_file, group.get("answer_table"))
        observed = _read(prediction_file, group.get("prediction_table"))
        if not isinstance(expected, list) or not isinstance(observed, list):
            raise ValueError(f"Evaluation table {group['name']} must contain row objects.")
        def group_rows(rows):
            results = defaultdict(list)
            for row in rows:
                index = tuple(str(row.get(field, "")) for field in keys)
                if any(row.get(field) in (None, "") for field in keys):
                    raise ValueError(f"Missing key fields {keys} in table {group['name']}.")
                results[index].append(row)
            return results
        expected_by = group_rows(expected)
        actual_by = group_rows(observed)
        for key, expected_rows in expected_by.items():
            actual_rows = actual_by.get(key, [])
            if len(expected_rows) != 1 or len(actual_rows) > 1:
                items.append({"table": group["name"], "key": key, "status": "ambiguous",
                              "expected_rows": len(expected_rows), "actual_rows": len(actual_rows)})
                continue
            if not actual_rows:
                items.append({"table": group["name"], "key": key, "status": "missing"})
                continue
            e, a = expected_rows[0], actual_rows[0]
            mismatch = {}
            for column in columns:
                if column not in e or column not in a or not _equal(e.get(column), a.get(column), group.get("tolerance", {}).get(column)):
                    mismatch[column] = {"expected": e.get(column), "actual": a.get(column)}
            items.append({"table": group["name"], "key": key, "status": "different" if mismatch else "match",
                          **({"fields": mismatch} if mismatch else {})})
        for key in sorted(actual_by.keys() - expected_by.keys()):
            details.append({"table": group["name"], "key": key, "status": "unexpected",
                            "rows": len(actual_by[key])})
    stat = {name: sum(row["status"] == name for row in items)
            for name in ("match", "missing", "different", "ambiguous")}
    return {"expected_items": len(items), **stat, "unexpected": len(details),
            "exact_coverage": stat["match"] / len(items) if items else None, "items": items, "extras": details}

def compare_ncrp(case, observations):
    """Compare FIFO edges against bank-reported disputed transfers and exits."""
    claimed = {claim["ack"] for claim in case["claims"]}
    expected, predicted = defaultdict(int), defaultdict(int)
    evidence = defaultdict(list)
    predicted_evidence = defaultdict(set)
    parent_limits = {}
    for item in observations:
        if item.ack not in claimed or item.disputed is None or item.kind not in {
                "Money Transfer to", "Withdrawal through ATM", "Cash Withdrawal through Cheque"}:
            continue
        if item.kind == "Money Transfer to":
            subgroup = (item.account, item.receiver, item.outbound_utr, "")
        else:
            kind = "ATM" if item.kind == "Withdrawal through ATM" else "CHEQUE"
            status = item.time.astimezone(IST).date().isoformat()
            subgroup = (item.account, kind, "", status)
        key = (item.ack, item.inbound_utr, *subgroup)
        expected[key] += item.disputed
        evidence[key].append(item.source)
    for link in case["trails"]["FIFO"]["edges"]:
        if link["transfer_utr"]:
            parent = (link["receiver"], link["transfer_utr"])
            parent_limits[parent] = max(parent_limits.get(parent, 0), link["gross_paise"])
        if link["layer"] == 0:
            continue
        if link["kind"] in {"ATM", "CHEQUE"}:
            from .types import time_value
            day = time_value(link["time"])[0].astimezone(IST).date().isoformat()
            subgroup = (link["sender"], link["kind"], "", day)
        elif link["transfer_utr"]:
            subgroup = (link["sender"], link["receiver"], link["transfer_utr"], "")
        else:
            continue
        key = (link["ack"], link["parent_utr"], *subgroup)
        predicted[key] += link["traced_paise"]
        predicted_evidence[key].update(link["evidence"])
    expected_totals = defaultdict(int)
    for key, disputed in expected.items():
        expected_totals[key[:3]] += disputed
    by_gross = defaultdict(list)
    for key, traced in predicted.items():
        by_gross[(key[0], *key[2:])].append((key[1], traced))
    expected_by_gross = {(key[0], *key[2:]) for key in expected}
    items = []
    for key in sorted(expected.keys() | predicted.keys()):
        e, p = expected.get(key), predicted.get(key)
        parent_limit = parent_limits.get((key[2], key[1]))
        reported_total = expected_totals.get(key[:3])
        above_inbound = (parent_limit is not None and reported_total is not None and reported_total > parent_limit)
        alternatives = [{"parent_utr": utr, "traced_paise": quantity} for utr, quantity in
                        sorted(by_gross.get((key[0], *key[2:]), ())) if utr != key[1]]
        if e == p:
            reason = "exact"
        elif e is not None and above_inbound:
            reason = "reference outbound shares exceed observed parent credit"
        elif e is not None and p is not None:
            reason = "same action and parent with a different disputed share"
        elif e is not None and alternatives:
            reason = "same observed action allocated to a different parent lot"
        elif e is not None:
            reason = "reference action absent from the attributed FIFO trail"
        elif (key[0], *key[2:]) in expected_by_gross:
            reason = "statement-derived parent allocation absent from the reference"
        else:
            reason = "statement-derived action absent from the reference"
        items.append({"key": key, "reference_paise": e, "predicted_paise": p, "reason": reason,
                      "reference_evidence": evidence[key], "statement_evidence": sorted(predicted_evidence[key]),
                      "other_predicted_parents": alternatives,
                      "observed_parent_credit_paise": parent_limit, "reported_parent_outbound_paise": reported_total})
    return {"comparison": "Resource-bank NCRP actions for three supplied complaints. ATM and cheque rows "
                          "are grouped by account, parent UTR, action and IST day. This is not the official key.",
            "expected_groups": len(expected), "predicted_groups": len(predicted),
            "gross_reference_groups_touched": len(expected_by_gross & by_gross.keys()),
            "gross_reference_groups": len(expected_by_gross),
            "counts": {k: sum(x["reason"] == k for x in items) for k in sorted({x["reason"] for x in items})},
            "items": items}

def ncrp_report_metrics(case, observations):
    """Summarize observed references at debit level, independent of lot attribution."""
    groups = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for item in compare_ncrp(case, observations)["items"]:
        ack, _, sender, recipient, utr, day = item["key"]
        bucket = groups[ack][sender, recipient, utr, day]
        bucket[0] += item["reference_paise"] or 0
        bucket[1] += item["predicted_paise"] or 0
    def summarize(values):
        eligible = [(expected, actual) for expected, actual in values if expected > 0]
        total = sum(expected for expected, _ in eligible)
        return {"debit_groups": len(eligible), "within_one_rupee": sum(abs(e-a) <= 100 for e,a in eligible),
                "reference_paise": total,
                "overlap_paise": sum(min(e,a) for e,a in eligible)}
    return {"all": summarize(pair for values in groups.values() for pair in values.values()),
            **{ack: summarize(values.values()) for ack, values in groups.items()}}

def compare_uploaded_key(case, key_bytes, suffix, schema):
    """Score the already-processed case. The key is discarded after comparison."""
    if suffix not in {".json", ".csv", ".xlsx"} or not isinstance(schema, dict):
        raise ValueError("Use a JSON, CSV, or XLSX key and a JSON scoring specification.")
    tables = schema.get("tables")
    if not isinstance(tables, list) or not tables or len(tables) > 32 or any(
            not isinstance(table, dict) or table.get("answer_file") or table.get("prediction_file")
            or not table.get("keys") or not table.get("columns") for table in tables):
        raise ValueError("Provide a scoring specification for the uploaded single key file.")
    with TemporaryDirectory(prefix="anveshan-judge-") as directory:
        root = Path(directory)
        answer = root / ("answer" + suffix)
        answer.write_bytes(key_bytes)
        adapter = schema.get("prediction_adapter")
        kind = adapter.get("format", "json") if isinstance(adapter, dict) else "json"
        if kind not in {"json", "csv", "xlsx"}:
            raise ValueError("Choose a single-file prediction adapter.")
        computed = root / ("computed." + kind)
        write_predictions(prediction(case), computed, adapter)
        return compare(computed, answer, schema)
