from collections import defaultdict

from .types import IST, UTC

def _window(times):
    return " through ".join(
        f"{stamp.astimezone(IST).isoformat()} IST / {stamp.astimezone(UTC).isoformat()} UTC"
        for stamp in (min(times), max(times))
    )

def drafts(claims, statements, trails, infra, lawful=None):
    by_ack = defaultdict(list)
    tracked = defaultdict(set)
    for claim in claims:
        by_ack[claim.ack].append(claim)
    for edge in trails["edges"]:
        tracked[edge["ack"]].update((edge["sender"], edge["receiver"]))
    output = []
    def add(ack, kind, holder, body, **facts):
        output.append({"ack": ack, "kind": kind, "holder": holder, "status": "draft_for_officer_review",
                       "facts": facts,
                       "body": f"Draft for the authorised investigating officer\nReference {ack}\n"
                               f"Recipient {holder}\n\n{body}\n\nVerify scope and the applicable legal channel "
                               "before signature. The supplied template references BNSS section 94 for a notice to produce records."})
    for ack, group in sorted(by_ack.items()):
        window = _window([claim.time for claim in group])
        first_accounts = {edge["receiver"] for edge in trails["edges"]
                          if edge["ack"] == ack and edge["layer"] == 0}
        counterparties = (tracked[ack] | first_accounts) - {claim.account for claim in group}
        for account in sorted(counterparties):
            statement = statements.get(account)
            if statement is None and not account.isdigit():
                continue
            holder = f"{statement.bank} nodal officer" if statement else "Recipient bank nodal officer (resolve bank first)"
            ref = statement.ifsc if statement else "pending verification"
            references = sorted({edge["transfer_utr"] or edge["parent_utr"] for edge in trails["edges"]
                                 if edge["ack"] == ack and account in (edge["receiver"], edge["sender"])} - {""})
            add(ack, "bank", holder, f"Account {account} | IFSC {ref}\nComplaint window {window}\n"
                f"Relevant UTRs {', '.join(references)}\n\nPlease preserve full statements, "
                "counterparty and action details. Where authorised, request account-opening, KYC, "
                "login timestamp/time zone, source IP and port, device, ATM/cheque records and present balance or lien status."
                "\nAny hold decision requires the officer and bank process.",
                account=account, ifsc=statement.ifsc if statement else "", utr=", ".join(references), when=window)
        claims_domains = set(infra.get("complaint_domains", {}).get(ack, []))
        if not claims_domains:
            continue
        for domain in sorted(claims_domains):
            registrars = [edge["to"].split(":", 1)[1] for edge in infra["graph"]
                          if edge["from"] == f"domain:{domain}" and edge["relation"] == "registered_via_registrar"]
            add(ack, "registrar", registrars[0] if registrars else "Registrar (verify current holder)",
                f"Domain {domain}\nComplaint window {window}\n\nPlease preserve and, through the "
                "applicable process, provide registration account details, related domains, and signup/login IPs "
                "with exact timestamps, time zones and source ports where retained.", domain=domain, when=window)
            ips = {item["value"] for item in infra["history_matches"] if item["ack"] == ack and item["name"] == domain}
            ips.update(infra["dns"].get(domain, {}).get("A", []))
            ips.update(infra["dns"].get(domain, {}).get("AAAA", []))
            for ip in sorted(ips):
                rec = next((p for p in infra["ips"] if p["ip"] == ip), {})
                add(ack, "hosting", rec.get("org", "Network/provider contact (verify)"),
                    f"Domain {domain} | IP {ip} | AS {rec.get('asn', 'unknown')}\n"
                    f"Complaint window {window}\n\nPlease confirm the allocation during this window and preserve "
                    "relevant service and access records. Include exact UTC timestamps and source ports. "
                    "Shared IP evidence requires tenant-level corroboration.", domain=domain, ip=ip,
                    asn=rec.get("asn", ""), when=window)
    if lawful:
        for log in lawful["cgnat"]:
            if not str(log["port"]).isdigit() or not int(log["port"]):
                continue
            for ack in sorted({edge["ack"] for edge in trails["edges"]
                               if log["account"] in (edge["sender"], edge["receiver"])}):
                add(ack, "isp", "ISP legal compliance officer",
                    f"Account correlator {log['account']} | Public IP {log['ip']} | Source port {log['port']}\n"
                    f"Exact event {log['utc']} UTC / {log['ist']} IST\n\nPlease preserve the NAT allocation "
                    "for the exact IP, port and timestamp and respond through the applicable lawful process.",
                    account=log["account"], ip=log["ip"], port=log["port"], when=f'{log["ist"]} IST / {log["utc"]} UTC')
    return output
