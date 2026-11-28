from io import BytesIO
import json
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

def _display(value):
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, default=str)
    if value is None:
        return ""
    return value

def workbook_bytes(tables, headings=None):
    workbook = Workbook()
    workbook.remove(workbook.active)
    compact = Alignment(vertical="top")
    wrapped = Alignment(vertical="top", wrap_text=True)
    for label, rows in tables.items():
        rows = list(rows)
        sheet = workbook.create_sheet(label[:31])
        columns = (headings or {}).get(label) or list(dict.fromkeys(key for row in rows for key in row))
        if not columns:
            continue
        sheet.append(columns)
        for index, row in enumerate(rows, 2):
            for column, key in enumerate(columns, 1):
                value = _display(row.get(key))
                cell = sheet.cell(row=index, column=column, value=value)
                if isinstance(value, str):
                    cell.data_type = "s"
                    cell.alignment = wrapped if len(value) > 45 else compact
        for cell in sheet[1]:
            cell.font = Font(name="Calibri", bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1C242A")
        for index, key in enumerate(columns, 1):
            size = max([len(key)] + [min(70, len(str(_display(r.get(key))))) for r in rows[:120]])
            sheet.column_dimensions[get_column_letter(index)].width = min(58, max(14, size + 2))
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()

def _money(paise):
    return f"INR {paise / 100:,.2f}"

def _selected(case, ack, rule):
    if rule not in case["trails"]:
        raise ValueError("Unknown trace method.")
    summary = case["trails"][rule]
    roots = [row for row in summary["roots"] if not ack or row["ack"] == ack]
    edges = [row for row in summary["edges"] if not ack or row["ack"] == ack]
    return roots, edges

def report_excel(case, ack="", rule="FIFO"):
    roots, edges = _selected(case, ack, rule)
    statements = case.get("statements", {})
    reference = case.get("ncrp_report_metrics", {}).get(ack or "all", {}) if rule == "FIFO" else {}
    reference_count = reference.get("debit_groups", 0)
    reference_total = reference.get("reference_paise", 0)
    held = sum(sum(row["held"].values()) for row in roots)
    exited = sum(sum(row["terminal"].values()) for row in roots)
    entries = [
        ("Complaint scope", ack or "All supplied complaints"),
        ("Statements read", len(statements)),
        ("Transactions normalised", sum(row["row_count"] for row in statements.values())),
        ("Victim acknowledgements traced", len({row["ack"] for row in roots})),
        ("Victim UTRs traced", len(roots)),
        ("Victim money entering (INR)", sum(row["reported_paise"] for row in roots) / 100),
        ("Outside observed ledger (INR)", exited / 100),
        ("Still held (INR)", held / 100),
        ("NCRP debit groups matching within ₹1", f'{reference["within_one_rupee"]} of {reference_count}' if reference_count else "No comparable FIFO reference"),
        ("NCRP disputed value overlap at debit level (%)", round(100 * reference["overlap_paise"] / reference_total, 2) if reference_total else "No comparable FIFO reference"),
        ("Attribution rule", {"FIFO": "FIFO · oldest observed lots leave first", "LIFO": "LIFO · newest observed lots leave first",
                               "PRO": "Pro rata · each available lot shares the outgoing value"}.get(rule, rule)),
        ("Evidence chain", "Verified" if case["evidence_chain_valid"] else "Review required"),
        ("Infrastructure limitation", case["infrastructure"]["limitations"]),
    ]
    tables = {
        "Overview": [{"Item": key, "Value": value} for key, value in entries],
        "Victim UTRs": roots, "Money trail": edges,
        "Risk": [{k: v for k, v in row.items() if k != "features"} for row in case["risk"]],
        "Domains": [{"domain": domain, "rdap": record} for domain, record in case["infrastructure"]["domains"].items()],
        "Current DNS": [{"domain": domain, "record_type": record_type, "value": value}
                        for domain, records in case["infrastructure"].get("dns", {}).items()
                        for record_type, values in records.items() for value in values],
        "IP intelligence": case["infrastructure"]["ips"],
        "Historical DNS": case["infrastructure"]["history"],
        "Subdomains": case["infrastructure"].get("subdomains", []),
        "Certificates": case["infrastructure"].get("certificates", []),
        "Certificate leads": case["infrastructure"]["pivots"],
        "Payment windows": [row for row in case["infrastructure"].get("history_matches", [])
                            if not ack or row["ack"] == ack],
        "Timeline": [item for item in case["timeline"] if not ack or item.get("ack") in (None, ack)],
        "Evidence ledger": case["evidence"], "File warnings": case["parse_errors"],
        "Relationships": [link for link in case.get("graph", []) if not ack or link.get("ack") in (None, ack)],
        "Intake and routing": [case["intake"]] if "intake" in case else [],
        "Certification worksheet": [{"status": "Draft for officer and records custodian review",
            "case_reference": ack or "All supplied complaints", "source_exhibits": len(case["evidence"]),
            "custodian": "Pending officer confirmation", "source_device_or_system": "Pending officer confirmation",
            "extraction_method": "Pending custodian confirmation",
            "extraction_time_and_zone": "Pending custodian confirmation", "signature": "Pending signature"}],
    }
    return workbook_bytes({name: rows or [{"Status": "No records in this evidence scope"}]
                           for name, rows in tables.items()})

def report_pdf(case, ack="", rule="FIFO"):
    roots, edges = _selected(case, ack, rule)
    output = BytesIO()
    pdf = SimpleDocTemplate(output, title="Anveshan PS05 investigation report",
                            author="Team AgniBytes", leftMargin=42, rightMargin=42,
                            topMargin=45, bottomMargin=43)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="SmallMono", fontName="Courier", fontSize=7.4, leading=10,
                              firstLineIndent=0, alignment=TA_LEFT, wordWrap="CJK"))
    def paragraph(text, style="BodyText"):
        return Paragraph(escape(str(text)).replace("\n", "<br/>"), styles[style])
    body = [paragraph("Anveshan | Case report", "Title"),
            paragraph(f"Complaint {ack or 'All supplied cases'}  •  {rule} attribution"),
            paragraph(f"Verified seeds {_money(sum(r['reported_paise'] for r in roots))} · {len(roots)} UTRs"),
            paragraph("Findings and limitations", "Heading2"),
            paragraph("Attribution depends on observed statements and the selected lot method. "
                      "Date-only records retain ordering uncertainty. Terminal legs identify the last observed movement. "
                      "Passive infrastructure, including geolocation, has investigative value and requires corroboration."),
            paragraph("Reported UTRs", "Heading2")]
    rows = [[paragraph(name) for name in ("UTR", "Reported", "Held", "Outside observed ledger")]]
    for root in roots:
        rows.append([paragraph(root["victim_utr"], "SmallMono"), paragraph(_money(root["reported_paise"])),
                     paragraph(_money(sum(root["held"].values()))), paragraph(_money(sum(root["terminal"].values())))])
    table = Table(rows, colWidths=[141, 102, 102, 139], repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f0ece6")),
                               ("LINEBELOW", (0, 0), (-1, -1), .35, colors.HexColor("#d4cfc7")),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    body += [table, paragraph("Risk indicators", "Heading2")]
    for row in case["risk"]:
        codes = ", ".join(s["code"] for s in row["signals"]) or "No configured signal"
        body.append(paragraph(f"{row['account']} · {row['bank']} · {row['band']} ({row['score']}) · {codes}"))
    body += [paragraph("Passive infrastructure", "Heading2"),
             paragraph(f"Snapshot {case['infrastructure']['snapshot'] or 'Unavailable'}"),
             paragraph(case["infrastructure"]["limitations"])]
    selected = set(case["infrastructure"]["complaint_domains"].get(ack, ()))
    for domain, record in sorted(case["infrastructure"]["domains"].items()):
        if selected and domain not in selected:
            continue
        dates = ", ".join(f"{e['eventAction']} {e['eventDate']}" for e in record.get("events", []))
        addresses = ", ".join(case["infrastructure"]["dns"].get(domain, {}).get("A", []))
        body.append(paragraph(f"{domain} · {dates} · IPv4 {addresses or 'unavailable'}"))
    for pivot in case["infrastructure"]["pivots"]:
        body.append(paragraph(f"Shared certificate lead {pivot['domain']} via {pivot['via']} · {pivot['evidence']}"))
    for ip in case["infrastructure"]["ips"]:
        body.append(paragraph(f"{ip['ip']} · AS{ip['asn']} · {ip['org']} · {ip['region']} · {ip.get('anon_flag') or 'no snapshot indicator'}"))
    body += [paragraph("Money-trail evidence", "Heading2")]
    combined = {}
    for edge in edges:
        key = (edge["victim_utr"], edge["event_id"])
        if key in combined:
            combined[key]["traced_paise"] += edge["traced_paise"]
        else:
            combined[key] = edge.copy()
    for edge in combined.values():
        stamp = edge["time"] if edge["precision"] != "date" else edge["time"] + " (date-only source)"
        body.append(paragraph(f"{edge['victim_utr']} · {edge['sender']} → {edge['receiver']} · {_money(edge['traced_paise'])} · {stamp}"))
        body.append(paragraph(" | ".join(edge["evidence"]), "SmallMono"))
    body += [paragraph("Evidence ledger", "Heading2"),
             paragraph("SHA-256 hashes identify source files. The chain can be verified against the supplied exhibit files.")]
    for entry in case["evidence"]:
        body.append(paragraph(f"{entry['id']} {entry['source']}\n{entry['sha256']}\nChain {entry['chain']}", "SmallMono"))
        body.append(Spacer(1, 4))
    body += [paragraph("Electronic-record certification worksheet", "Heading2"),
             paragraph("Draft for the officer and records custodian. Use the exhibit index above when reviewing "
                       "the certification process referenced in the supplied BSA section 63 template."),
             paragraph("Custodian and role: _____________________  Source device or system: _____________________"),
             paragraph("Extraction method: _____________________  Date, time and zone: _____________________"),
             paragraph("Review and signatures: __________________________________________________________")]
    def footer(canvas, document):
        canvas.setFillColor(colors.HexColor("#555555"))
        canvas.setFont("Helvetica", 8)
        canvas.drawString(42, 25, "ANVESHAN / PS05  |  OFFICER REVIEW")
        canvas.drawRightString(document.pagesize[0] - 42, 25, str(document.page))
    pdf.build(body, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()
