from collections import defaultdict
from dataclasses import asdict
import json
from pathlib import Path
import re

from . import evidence, infra
from .ingest import read_claims, read_statements
from .ml import apply_model
from .ncrp import read_ncrp
from .requests import drafts
from .risk import analyze
from .trace import trace
from .transfers import build_transfers, ledger_order
from .types import IST

RULES = ("FIFO", "LIFO", "PRO")

def config_at(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))

def _case_metadata(root, passive):
    result = {}
    for path in sorted(root.glob("complaint*.md")):
        content = path.read_text(encoding="utf-8-sig")
        ack = re.search(r"Complaint\s+(\d+)", content).group(1)
        indicator_line = next((line for line in content.splitlines() if "Suspect indicators" in line), "")
        domains = [domain for domain in passive["domains"] if domain.lower() in indicator_line.lower()]
        category = re.search(r"\*\*Category:\*\*\s*(.+)", content)
        result[ack] = {"ack": ack, "description": category.group(1).strip() if category else "Reported fraud",
                       "domains": domains, "source": path.name}
    return result

def _summary(claims, trails):
    holds = defaultdict(lambda: defaultdict(int))
    terminal = {}
    for method, run in trails.items():
        terminal[method] = defaultdict(int)
        for entry in run["roots"]:
            for account, amount in entry["held"].items():
                holds[account][method] += amount
            for sink, amount in entry["terminal"].items():
                terminal[method][sink] += amount
    ranges = [{"account": account, "minimum": min(values.get(rule, 0) for rule in RULES),
               "maximum": max(values.get(rule, 0) for rule in RULES),
               "by_rule": {rule: values.get(rule, 0) for rule in RULES}}
              for account, values in holds.items()]
    return {"reported_paise": sum(claim.amount for claim in claims),
            "verified_roots": len(trails["FIFO"]["roots"]), "reported_roots": len(claims),
            "held_ranges": sorted(ranges, key=lambda r: (-r["minimum"], -r["maximum"], r["account"])),
            "exits": terminal}

def load_case(root, config, model=None, *, simulated=False, use_ncrp=True):
    root = Path(root).resolve()
    bank_dir = root / "01_bank_statements"
    complaint_dir = root / "02_complaints"
    if not bank_dir.is_dir() or not complaint_dir.is_dir():
        raise ValueError("Case root must contain 01_bank_statements and 02_complaints.")
    statements, errors = read_statements(bank_dir)
    if not statements:
        raise ValueError(f"No statements were imported. {errors}")
    claims = read_claims(complaint_dir)
    observations = read_ncrp(complaint_dir / "ncrp_money_trail_exports") if use_ncrp else []
    events, issues = build_transfers(statements, claims, observations)
    ordered, order_issues = ledger_order(events)
    trails = {rule: trace(statements, ordered, rule) for rule in RULES}
    infrastructure = infra.passive(root / "05_infrastructure", claims)
    case_meta = _case_metadata(complaint_dir, infrastructure)
    infrastructure["complaint_domains"] = {key: value["domains"] for key, value in case_meta.items()}
    # Add time-window evidence for complaint domains that have an exact
    # complaint association, including payments reported to a bank account.
    history = infrastructure["history_matches"]
    history_keys = {(row["utr"], row["name"], row["evidence"]) for row in history}
    for claim in claims:
        domain_set = set(infrastructure["complaint_domains"].get(claim.ack, ()))
        day = claim.time.date().isoformat()
        for row in infrastructure["history"]:
            key = (claim.utr, row["name"], row["evidence"])
            same_namespace = any(row["name"] == domain or row["name"].endswith("." + domain) for domain in domain_set)
            if key not in history_keys and same_namespace and row["first_seen"] <= day <= row["last_seen"]:
                history.append({"utr": claim.utr, "ack": claim.ack, "utc": claim.time.isoformat(),
                                "ist": claim.time.astimezone(IST).isoformat(), **row})
                history_keys.add(key)
    restricted = infra.lawful_demo(root / "06_lawful_responses_SIMULATED") if simulated else None
    risk = analyze(statements, events, config["rules"])
    if model:
        apply_model(model, risk)
    if restricted:
        contextual = analyze(statements, events, config["rules"], simulated_reactivation=restricted["reactivations"])
        restricted["reactivation_signals"] = [signal | {"account": row["account"]}
                                              for row in contextual for signal in row["signals"]
                                              if signal["basis"] == "simulated_lawful_response"]
        del restricted["reactivations"]

    ledger = evidence.seal(root, [
        path for folder in (bank_dir, complaint_dir, root / "05_infrastructure", root / "07_request_templates")
        for path in folder.rglob("*") if path.is_file() and not path.is_symlink()
        and path.resolve().is_relative_to(root)
        and (use_ncrp or "ncrp_money_trail_exports" not in path.parts)
    ])
    graph = list(infrastructure["graph"])
    for claim in claims:
        graph.append({"from": f"complaint:{claim.ack}", "to": f"utr:{claim.utr.lower()}",
                      "relation": "complaint_payment", "layer": "bridge", "strength": "reported", "evidence": claim.source})
        graph.append({"from": f"utr:{claim.utr.lower()}", "to": f"account:{claim.account}",
                      "relation": "reporting_account", "layer": "bridge", "strength": "reported", "evidence": claim.source})
        for domain in infrastructure["complaint_domains"].get(claim.ack, ()):
            graph.append({"from": f"complaint:{claim.ack}", "to": f"domain:{domain}",
                          "relation": "complaint_indicator", "layer": "bridge", "strength": "reported", "evidence": claim.source})
        if "@" in claim.beneficiary:
            graph.append({"from": f"utr:{claim.utr.lower()}", "to": f"upi:{claim.beneficiary.lower()}",
                          "relation": "reported_beneficiary", "layer": "bridge", "strength": "reported", "evidence": claim.source})
    for event in events:
        if event.claim and event.credit:
            graph.append({"from": f"utr:{event.utr.lower()}", "to": f"account:{event.receiver}",
                          "relation": "verified_recipient", "layer": "bridge", "strength": event.strength,
                          "evidence": event.evidence})
    shared = defaultdict(set)
    for edge in trails["FIFO"]["edges"]:
        for account in (edge["sender"], edge["receiver"]):
            if account in statements:
                shared[account].add(edge["ack"])
    cross_case = [{"account": account, "acknowledgements": sorted(acks)}
                  for account, acks in sorted(shared.items()) if len(acks) > 1]
    for item in cross_case:
        for ack in item["acknowledgements"]:
            graph.append({"from": f"complaint:{ack}", "to": f"account:{item['account']}",
                          "relation": "shared_traced_account", "layer": "cross-case", "strength": "trace_assumption",
                          "evidence": [e["event_id"] for e in trails["FIFO"]["edges"] if e["ack"] == ack and
                                       item["account"] in (e["sender"], e["receiver"])]})
    by_ip = defaultdict(set)
    for item in history:
        if item["type"] in {"A", "AAAA"}:
            by_ip[item["value"]].add(item["ack"])
    shared_infra = [{"ip": ip, "acknowledgements": sorted(acks), "strength": "shared infrastructure lead"}
                    for ip, acks in sorted(by_ip.items()) if len(acks) > 1]
    pivot_groups = defaultdict(set)
    pivot_evidence = defaultdict(set)
    for pivot in infrastructure["pivots"]:
        acks = {ack for ack, domains in infrastructure["complaint_domains"].items() if pivot["via"] in domains}
        for row in infrastructure["history"]:
            if row["name"] != pivot["domain"] or row["type"] not in {"A", "AAAA"}:
                continue
            apices = {claim.ack for claim in claims if claim.ack in acks and
                      row["first_seen"] <= claim.time.date().isoformat() <= row["last_seen"]}
            linked = by_ip[row["value"]] | apices
            if apices and len(linked) > 1:
                pivot_groups[row["value"]].update(linked)
                pivot_evidence[row["value"]].update((row["evidence"], pivot["evidence"]))
    shared_infra.extend({"ip": ip, "acknowledgements": sorted(acks), "strength": "shared IP through a certificate pivot",
                         "evidence": sorted(pivot_evidence[ip])} for ip, acks in sorted(pivot_groups.items()))
    for event in trails["FIFO"]["edges"]:
        graph.append({"from": f"account:{event['sender']}", "to": f"account:{event['receiver']}",
                      "relation": event["kind"], "layer": "money", "strength": event["strength"],
                      "evidence": event["evidence"], "traced_paise": event["traced_paise"],
                      "event_id": event["event_id"], "ack": event["ack"], "victim_utr": event["victim_utr"]})
    for item in infrastructure["ips"]:
        if "CGNAT" in (item.get("type", "") + item.get("note", "")).upper():
            graph.append({"from": f"ip:{item['ip']}", "to": f"pending:subscriber allocation for {item['ip']}",
                          "relation": "requires_port_time_and_lawful_response", "layer": "pending",
                          "strength": "unconfirmed", "evidence": item["evidence"]})

    timeline = [{"time": claim.time.isoformat(), "precision": "minute", "kind": "complaint_payment",
                 "label": claim.utr, "ack": claim.ack, "evidence": claim.source} for claim in claims]
    timeline.extend({"time": event["eventDate"], "precision": "date", "kind": event["eventAction"], "label": domain,
                     "evidence": f"{domain}.json"} for domain, record in infrastructure["domains"].items()
                    for event in record.get("events", ()))
    timeline.extend({"time": item["logged_at"], "precision": "second", "kind": "certificate_transparency",
                     "label": item["common_name"], "evidence": item["evidence"]} for item in infrastructure["certificates"])
    timeline.extend({"time": edge["time"], "precision": edge["precision"], "kind": edge["kind"], "ack": edge["ack"],
                     "label": f"{edge['sender']} → {edge['receiver']}", "evidence": edge["evidence"]}
                    for edge in trails["FIFO"]["edges"] if edge["layer"] > 0)
    entity = {}
    for account, statement in statements.items():
        entity[account] = {"account": account, "bank": statement.bank, "owner": statement.owner, "ifsc": statement.ifsc,
                           "opening_paise": statement.opening, "closing_paise": statement.closing,
                           "row_count": len(statement.rows), "source": statement.source, "issues": statement.issues}
    output = {"schema_version": 1, "mode": "offline investigation", "case_metadata": list(case_meta.values()),
              "claims": [asdict(c) | {"time": c.time.isoformat()} for c in claims],
              "summary": _summary(claims, trails), "statements": entity, "parse_errors": errors,
              "transfer_count": len(events), "transfer_diagnostics": issues + order_issues,
              "ncrp_observation_count": len(observations),
              "model_evaluation": model.get("precision_evaluation") if model else None,
              "risk": risk, "risk_weights": config["rules"]["weights"],
              "trails": trails, "infrastructure": infrastructure, "graph": graph,
              "cross_case": cross_case, "shared_infrastructure": shared_infra,
              "timeline": sorted(timeline, key=lambda item: (item["time"], item["kind"])),
              "evidence": ledger, "evidence_chain_valid": evidence.verify(ledger),
              "drafts": drafts(claims, statements, trails["FIFO"], infrastructure)}
    if restricted:
        restricted["drafts"] = [d for d in drafts(claims, statements, trails["FIFO"], infrastructure, restricted)
                                if d["kind"] == "isp"]
        restricted["evidence"] = evidence.seal(root, [
            path for path in (root / "06_lawful_responses_SIMULATED").glob("*")
            if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root)])
        output["restricted"] = restricted
    if use_ncrp and observations:
        from .judge import ncrp_report_metrics
        references = read_ncrp(complaint_dir / "ncrp_money_trail_exports", attribution=True)
        output["ncrp_report_metrics"] = ncrp_report_metrics(output, references)
    return output, statements

def statement_table(statement):
    return [{"time": row.time.isoformat(), "precision": row.precision, "direction": "CR" if row.signed > 0 else "DR",
             "amount_paise": abs(row.signed), "balance_paise": row.balance, "account": row.account,
             "counterparty": row.counterparty, "utr": row.utr, "narration": row.narration,
             "source": row.source, "field_confidence": {"amount": row.method if row.method.startswith("ocr") else "parsed",
                 "clock": row.precision, "counterparty": "from_narration",
                 "utr": "parsed" if row.utr else "unavailable"}}
            for row in statement.rows]
