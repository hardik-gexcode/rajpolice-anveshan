"""Review selected account IDs against partial NCRP exports and complaint records."""
from collections import defaultdict
import csv
from datetime import datetime
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from .types import clean, money, time_value


def _identifier(value):
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return clean(value)


def _stamp(value):
    try:
        stamp, precision = time_value(value)
        return stamp.isoformat(), precision
    except (ValueError, TypeError, OverflowError):
        return "", "unknown"


def _amount(value):
    try:
        return money(value) if clean(value) else None
    except ValueError:
        return None


def _possibly_relevant(path, needles):
    # XLSX literals can be shared strings, inline XML or numeric cells.
    # Fall back to row parsing for XML-escaped or rich-text shared strings.
    with ZipFile(path) as archive:
        for name in archive.namelist():
            if not name.endswith(".xml") or not (name.endswith("/sharedStrings.xml") or "/worksheets/" in name):
                continue
            raw = archive.read(name)
            if (any(needle in raw for needle in needles) or b"&#" in raw or
                    re.search(rb"<(?:\w+:)?r[ >]|<v>\s*\d+(?:\.\d+)?[eE]\+?\d+\s*</v>", raw)):
                return True
    return False


def _xlsx_rows(path, accounts):
    book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        for sheet in book:
            rows = iter(sheet.values)
            headers = {clean(value): i for i, value in enumerate(next(rows, ()))}
            sender_col = headers.get("Account No./ (Wallet /PG/PA) Id", headers.get("Account No."))
            ack_col = headers.get("Acknowledgement No.")
            if sender_col is None or ack_col is None:
                continue
            transfer = sheet.title.casefold() == "money transfer to"
            receiver_col = headers.get("Account No") if transfer else None
            for line, row in enumerate(rows, 2):
                def cell(index):
                    return row[index] if index is not None and index < len(row) else None

                sender, receiver = _identifier(cell(sender_col)), _identifier(cell(receiver_col))
                if sender not in accounts and receiver not in accounts:
                    continue
                ack = _identifier(cell(ack_col))
                if not ack:
                    continue
                stamp = next((cell(headers.get(name)) for name in (
                    "Transaction Date", "Withdrawal Date & Time", "Withdrawal Date", "Put on hold Date", "Date"
                ) if cell(headers.get(name)) is not None), None)
                timestamp, precision = _stamp(stamp)
                value = next((cell(headers.get(name)) for name in (
                    "Transaction Amount", "Withdrawal Amount", "Put on hold Amount"
                ) if cell(headers.get(name)) is not None), None)
                layer = _identifier(cell(headers.get("Layer")))
                yield {
                    "ack": ack, "sender": sender, "receiver": receiver,
                    "inbound_ref": _identifier(cell(headers.get("Transaction Id / UTR Number"))).upper(),
                    "outbound_ref": _identifier(cell(headers.get("Transaction ID / UTR Number"))).upper(),
                    "layer": int(layer) if layer.isascii() and layer.isdecimal() else None,
                    "time": timestamp, "precision": precision, "amount_paise": _amount(value),
                    "kind": "transfer" if transfer else sheet.title,
                    "source": f"{path.name} / {sheet.title} row {line}",
                }
    finally:
        book.close()


def _csv_rows(path, accounts):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for line, row in enumerate(csv.DictReader(handle), 2):
            account = _identifier(row.get("Account ID"))
            ack = _identifier(row.get("Acknowledgement No."))
            if account in accounts and ack:
                yield {
                    "ack": ack, "sender": "", "receiver": account, "inbound_ref": "",
                    "outbound_ref": _identifier(row.get("Transaction ID / UTR Number")).upper(),
                    "layer": None, "time": "", "precision": "unknown", "amount_paise": _amount(row.get("Amount")),
                    "kind": "complaint record", "source": f"{path.name} row {line}",
                }


def _linked_transfers(incoming, outgoing, minutes):
    inbound = defaultdict(list)
    for row in incoming:
        if row["outbound_ref"]:
            inbound[row["ack"], row["outbound_ref"]].append(row)
    links = []
    unresolved_time = 0
    for debit in outgoing:
        credit_rows = inbound.get((debit["ack"], debit["inbound_ref"]), [])
        if not credit_rows or not debit["outbound_ref"] or debit["inbound_ref"] == debit["outbound_ref"]:
            continue
        if len(credit_rows) != 1:
            continue
        credit = credit_rows[0]
        if any(row["precision"] not in ("minute", "second") for row in (credit, debit)):
            continue
        delay = (datetime.fromisoformat(debit["time"]) - datetime.fromisoformat(credit["time"])).total_seconds()
        if delay <= 0:
            unresolved_time += 1
        elif delay <= minutes * 60:
            links.append({"ack": debit["ack"], "credit": credit["source"], "debit": debit["source"],
                          "seconds": int(delay), "inbound_ref": credit["outbound_ref"],
                          "outbound_ref": debit["outbound_ref"]})
    return links, unresolved_time


def _export_signals(links, records, rules):
    by_credit = defaultdict(list)
    for link in links:
        by_credit[link["credit"]].append(link)
    signals = {}
    for reference, group in by_credit.items():
        # An outbound UTR recorded with inconsistent details is ambiguous.
        counts = defaultdict(int)
        for link in group:
            counts[link["outbound_ref"]] += 1
        debits = sorted(
            (records[link["debit"]] for link in group if counts[link["outbound_ref"]] == 1
             and (records[link["debit"]]["amount_paise"] or 0) > 0),
            key=lambda row: row["time"],
        )
        credit = records[reference]["amount_paise"] or 0
        debit_total = sum(row["amount_paise"] for row in debits)
        if (credit >= 100 * rules["rapid_min_rupees"] and credit > 0
                and debit_total >= credit * rules["rapid_fraction"]):
            signals.setdefault("RAPID", {"code": "RAPID", "points": rules["weights"]["RAPID"],
                                          "evidence": [reference, *(row["source"] for row in debits)],
                                          "credit_paise": credit, "linked_debits_paise": debit_total})
        for index, first in enumerate(debits):
            start = datetime.fromisoformat(first["time"])
            recipients = {}
            for debit in debits[index:]:
                delay = (datetime.fromisoformat(debit["time"]) - start).total_seconds()
                if delay > rules["fanout_minutes"] * 60:
                    break
                if debit["receiver"]:
                    recipients.setdefault(debit["receiver"], debit["source"])
                if len(recipients) >= rules["fanout_count"]:
                    signals.setdefault("FANOUT", {"code": "FANOUT", "points": rules["weights"]["FANOUT"],
                                                   "evidence": [reference, *recipients.values()],
                                                   "recipients": len(recipients), "seconds": int(delay)})
                    break
            if "FANOUT" in signals:
                break
    return list(signals.values())


def review_accounts(folder, accounts, rules):
    if not folder.is_dir():
        raise ValueError("Choose a folder containing the NCRP workbooks and complaint CSVs.")
    account_set = set(accounts)
    if not account_set or any(not re.fullmatch(r"[0-9]{6,24}", account) for account in account_set):
        raise ValueError("Provide account IDs as digit strings.")
    needles = [account.encode("ascii") for account in account_set]
    records = {}
    errors = []
    counts = {"xlsx": 0, "csv": 0}
    for path in sorted(folder.iterdir()):
        extension = path.suffix.lower()
        if not path.is_file() or extension not in (".xlsx", ".csv", ".zip"):
            continue
        if extension == ".zip":
            errors.append({"file": path.name, "reason": "ZIP not scanned. Supply its readable extracted workbooks."})
            continue
        try:
            if extension == ".xlsx":
                rows = list(_xlsx_rows(path, account_set)) if _possibly_relevant(path, needles) else []
            else:
                rows = list(_csv_rows(path, account_set))
        except BadZipFile:
            reason = "Invalid XLSX archive"
            try:
                with path.open("rb") as handle:
                    if handle.read(80).lstrip().lower().startswith((b"<!doctype html", b"<html")):
                        reason = "HTML page instead of XLSX"
            except OSError:
                pass
            errors.append({"file": path.name, "reason": reason})
            continue
        except (OSError, ValueError, csv.Error, InvalidFileException, KeyError) as error:
            errors.append({"file": path.name, "reason": type(error).__name__})
            continue
        counts[extension[1:]] += 1
        for row in rows:
            key = tuple(value for field, value in row.items() if field != "source")
            records.setdefault(key, row)

    results = []
    for account, reported_layer in accounts.items():
        matched = [row for row in records.values() if account in (row["sender"], row["receiver"])]
        incoming = [row for row in matched if row["kind"] == "transfer" and row["receiver"] == account]
        outgoing = [row for row in matched if row["kind"] == "transfer" and row["sender"] == account]
        complaints = {row["ack"] for row in matched}
        links, unresolved = _linked_transfers(incoming, outgoing, rules["rapid_minutes"])
        signals = _export_signals(links, {row["source"]: row for row in matched}, rules)
        results.append({
            "account": account, "reported_layer": reported_layer,
            "destination_layers": sorted({row["layer"] for row in incoming if row["layer"] is not None}),
            "onward_action_layers": sorted({row["layer"] for row in outgoing if row["layer"] is not None}),
            "complaints": len(complaints), "matches": len(matched), "incoming": len(incoming), "outgoing": len(outgoing),
            "rapid_links": links, "nonincreasing_time_links": unresolved, "evidence": matched,
            "export_signals": signals, "export_points": min(100, sum(signal["points"] for signal in signals)) if signals else None,
            "status": "Priority review" if links else "Evidence found" if matched else "No evidence found",
        })
    return {"files_scanned": counts, "files_skipped": errors, "rapid_window_minutes": rules["rapid_minutes"],
            "accounts": results}
