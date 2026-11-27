from collections import defaultdict
import csv
from datetime import timedelta
import ipaddress
import json
import re

from .types import IST, UTC, time_value

def _csv(path):
    if not path.is_file():
        return []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return [dict(row, evidence=f"{path.name} / row {index}")
                for index, row in enumerate(csv.DictReader(handle), 2)]

def _json(path):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}

def _node(kind, value):
    return f"{kind}:{value.strip().lower()}"

def correlate_time(timestamp, zones=IST):
    stamp, precision = time_value(timestamp, zones)
    return {"utc": stamp.isoformat(), "ist": stamp.astimezone(IST).isoformat(), "precision": precision}

def passive(root, claims=()):
    dns = _json(root / "dns_current_snapshot.json")
    history = _csv(root / "passive_dns_history.csv")
    certificates = _csv(root / "ct_log_certificates.csv")
    subdomains = _csv(root / "subdomains_discovered.csv")
    ips = _csv(root / "ip_intel.csv")
    indicators = _csv(root / "case_indicators.csv")
    domains = {}
    for path in sorted((root / "whois_rdap").glob("*.json")):
        record = _json(path)
        domains[record.get("ldhName", path.stem).lower()] = record
    graph = []
    def edge(kind_a, a, kind_b, b, relation, source, strength="observed", **fields):
        if a and b:
            graph.append({"from": _node(kind_a, a), "to": _node(kind_b, b),
                          "relation": relation, "evidence": source, "strength": strength,
                          "layer": "infrastructure", **fields})

    case_indicators = defaultdict(set)
    for indicator in indicators:
        case, kind, value = indicator["case"], indicator["type"], indicator["indicator"]
        case_indicators[case].add(_node(kind, value))
        edge("case", case, kind, value, "reported_indicator", indicator["evidence"])
    for domain, record in domains.items():
        source = f"{domain}.json"
        for entity in record.get("entities", []):
            roles = set(entity.get("roles", []))
            for field in entity.get("vcardArray", [None, []])[1]:
                if field[0] == "fn":
                    for role in roles & {"registrar", "reseller"}:
                        edge("domain", domain, role, field[-1], f"registered_via_{role}", source, "shared_service")
        for name in record.get("nameservers", []):
            edge("domain", domain, "domain", name["ldhName"], "rdap_nameserver", source, "shared_service")
    for name, record in dns.get("records", {}).items():
        for kind, values in record.items():
            for value in values:
                target = "ip" if kind in {"A", "AAAA"} else "text" if kind == "TXT" else "domain"
                edge("domain", name, target, value, f"dns_{kind}",
                     "dns_current_snapshot.json", "shared_service" if kind in {"NS", "MX"} else "observed",
                     observed_at=dns.get("snapshot_utc"))
                if kind == "TXT":
                    for match in re.findall(r"\bip[46]:([0-9a-fA-F:.]+)", value):
                        edge("domain", name, "ip", match, "spf_sender_ip", "dns_current_snapshot.json",
                             "mail_lead", observed_at=dns.get("snapshot_utc"))
    for item in history:
        edge("domain", item["name"], "ip" if item["type"] in {"A", "AAAA"} else "domain",
             item["value"], "historical_dns", item["evidence"], "observed",
             first_seen=item["first_seen"], last_seen=item["last_seen"], note=item.get("note"))
    for item in certificates:
        for name in sorted(set(item["san_names"].split(";")) | {item["common_name"]}):
            edge("certificate", item["crtsh_id"], "domain", name, "certificate_san", item["evidence"],
                 "shared_certificate", observed_at=item["logged_at"])
    for item in subdomains:
        name = f'{item["subdomain"]}.{item["domain"]}'
        edge("domain", item["domain"], "domain", name, "subdomain", item["evidence"])
        try:
            target = str(ipaddress.ip_address(item["resolves_to"]))
        except ValueError:
            target = None
        if target:
            edge("domain", name, "ip", target, "passive_subdomain_answer", item["evidence"],
                 "infrastructure_lead", note=item.get("note"))
    for item in ips:
        ip = str(ipaddress.ip_address(item["ip"]))
        edge("ip", ip, "asn", item["asn"], "asn_snapshot", item["evidence"], "shared_service")
        edge("ip", ip, "provider", item["org"], "provider_snapshot", item["evidence"], "shared_service")
        edge("ip", ip, "domain", item["reverse_dns"], "reverse_dns", item["evidence"], "infrastructure_lead")

    direct = {value[7:] for group in case_indicators.values() for value in group if value.startswith("domain:")}
    pivots = []
    for cert in certificates:
        names = {n.lower() for n in cert["san_names"].split(";")} | {cert["common_name"].lower()}
        for candidate in sorted((names & set(domains)) - direct):
            for source in sorted(names & direct):
                pivots.append({"domain": candidate, "via": source, "certificate": cert["crtsh_id"],
                               "evidence": cert["evidence"], "strength": "shared_certificate"})
    history_matches = []
    for claim in claims:
        day = claim.time.astimezone(UTC).date().isoformat()
        linked_cases = {indicator["case"] for indicator in indicators if indicator["type"] == "upi"
                        and indicator["indicator"].lower() in claim.beneficiary.lower()}
        linked_domains = {value for case in linked_cases for value in case_indicators[case]
                          if value.startswith("domain:")}
        for item in history:
            if item["first_seen"] <= day <= item["last_seen"] and _node("domain", item["name"]) in linked_domains:
                history_matches.append({"utr": claim.utr, "ack": claim.ack, "utc": claim.time.isoformat(),
                                        "ist": claim.time.astimezone(IST).isoformat(), **item})
    return {"snapshot": dns.get("snapshot_utc"), "domains": domains, "dns": dns.get("records", {}),
            "ips": ips, "history": history, "certificates": certificates, "subdomains": subdomains,
            "indicators": indicators, "graph": graph, "pivots": pivots, "history_matches": history_matches,
            "limitations": "Snapshot evidence and shared network services provide leads. Geolocation and cohosting cannot establish identity."}

def lawful_demo(root):
    """Read only explicitly authorized supplied synthetic responses."""
    logins = _csv(root / "bank_login_logs_demo_response.csv")
    cgnat = _csv(root / "isp_cgnat_demo_response.csv")
    kyc = _csv(root / "bank_kyc_demo_response.csv")
    hosts = []
    for path in sorted(root.glob("hosting_*_demo_response.txt")):
        for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
            match = re.search(r"(\S+Z)\s+src\s+(\S+):(\d+|-)\s+(.+)$", line)
            if not match:
                continue
            ts, ip, port, action = match.groups()
            hosts.append({"ip": ip, "port": port, "action": action,
                          "evidence": f"{path.name} / line {number}", **correlate_time(ts, UTC)})
    def allocation(ip, port, stamp):
        candidates = []
        if port.isdigit() and 0 < int(port) <= 65535:
            for item in cgnat:
                observed, _ = time_value(item["timestamp_UTC"], UTC)
                if (ip, port) != (item["public_ip"], item["public_port"]):
                    continue
                interval = re.search(r"\b(\d\d:\d\d)-(\d\d:\d\d)\s+UTC", item.get("note", ""))
                inside = False
                if interval and stamp.date() == observed.date():
                    before, after = interval.groups()
                    end = stamp.replace(hour=int(after[:2]), minute=int(after[3:]), second=0, microsecond=0)
                    begin = stamp.replace(hour=int(before[:2]), minute=int(before[3:]), second=0, microsecond=0)
                    inside = begin <= stamp < end
                if stamp == observed or inside:
                    candidates.append(item)
        phones = {item["subscriber_msisdn"] for item in candidates}
        return (next(iter(phones)) if len(phones) == 1 else None,
                [item["evidence"] for item in candidates])

    out, reactivation, host_allocations = [], {}, []
    for host in hosts:
        stamp, _ = time_value(host["utc"], UTC)
        subscriber, sources = allocation(host["ip"], host["port"], stamp)
        host_allocations.append((host, stamp, subscriber, sources))
    host_correlations = []
    for login in logins:
        stamp, _ = time_value(login["timestamp_IST"])
        if "RE-ACTIVATION" in login["event"].upper():
            reactivation[login["account_ref"]] = (stamp, login["evidence"])
        ip, port = login["source_ip"], login["source_port"]
        identified, records = allocation(ip, port, stamp)
        out.append({"account": login["account_ref"], "ip": ip, "port": port or None,
                    **correlate_time(login["timestamp_IST"]), "event": login["event"],
                    "match": "simulated_allocation_match" if identified else "unresolved",
                    "subscriber": identified,
                    "evidence": [login["evidence"], *records]})
        for host, host_stamp, subscriber, host_records in host_allocations:
            if ((ip, port) == (host["ip"], host["port"]) and identified and subscriber == identified
                    and abs(stamp - host_stamp) <= timedelta(minutes=30) and set(records) & set(host_records)
                    and "FAILED" not in host["action"].upper()):
                host_correlations.append({"account": login["account_ref"], "ip": ip, "port": port,
                                          "bank_time_utc": stamp.isoformat(), "host_time_utc": host["utc"],
                                          "basis": "same simulated CGNAT allocation record",
                                          "evidence": [login["evidence"], host["evidence"], *records]})
    registrars = []
    for path in sorted(root.glob("registrar_*_demo_response.txt")):
        for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
            if line.startswith("Domains in this account:"):
                registrars.append({"domains": [value.strip() for value in line.partition(":")[2].split(",")],
                                   "basis": "simulated registrar account response", "evidence": f"{path.name} / line {number}"})
    return {"status": "SIMULATED - restricted review", "cgnat": out, "hosting_events": hosts,
            "host_correlations": host_correlations, "registrar_correlations": registrars, "kyc": kyc,
            "reactivations": reactivation}
