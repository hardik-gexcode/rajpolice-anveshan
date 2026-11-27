from collections import defaultdict, deque
import csv
from dataclasses import replace
from datetime import datetime
from pathlib import Path
import re

from openpyxl import load_workbook
import pdfplumber

from .ocr import scanned_tables
from .types import Claim, Row, Statement, UTC, clean, money, time_value, utr_value

LAYOUTS = {
    "sbi": (0, 2, 3, 4, 5, 6),
    "hdfc": (0, 1, 2, 4, 5, 6),
    "icici": (2, 4, 3, 5, 6, 7),
    "axis": (0, 2, 1, 3, 4, 5),
    "kotak": (1, 3, 4, 5, 6, 7),
    "pnb": (1, 2, 4, 5, 6, 7),
    "bob": (0, 2, 3, 4, 5, 6),
}

def _kind(header):
    cells = [clean(cell).lower() for cell in header]
    values = set(cells)
    if {"txn date", "ref no./cheque no.", "debit", "credit"} <= values:
        return "sbi"
    if {"narration", "chq./ref.no.", "closing balance"} <= values:
        return "hdfc"
    if {"transaction date", "transaction remarks", "balance (inr )"} <= values:
        return "icici"
    if {"tran date", "particulars", "dr", "cr", "bal"} <= values:
        return "axis"
    if {"transaction date", "description", "chq / ref no."} <= values:
        return "kotak"
    if {"txn date", "description", "dr amount", "cr amount"} <= values:
        return "pnb"
    return None

def _table_rows(path):
    if path.suffix.lower() == ".pdf":
        with pdfplumber.open(path) as pdf:
            if not any(page.chars for page in pdf.pages):
                metadata, rows = scanned_tables(path)
                return metadata, [("bob", location, cells) for location, cells in rows], "ocr"
            metadata, rows = [], []
            for number, page in enumerate(pdf.pages, 1):
                page_text = page.extract_text() or ""
                metadata += page_text.splitlines()
                kind = None
                for table in page.extract_tables():
                    for index, cells in enumerate(table, 1):
                        header = _kind(cells)
                        if header:
                            kind = header
                        elif kind and any(cells):
                            rows.append((kind, f"page {number} table row {index}", cells))
            return metadata, rows, "text"
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as handle:
            sheets = {"CSV": list(csv.reader(handle))}
    else:
        workbook = load_workbook(path, read_only=True, data_only=True, keep_links=False)
        try:
            sheets = {sheet.title: list(sheet.values) for sheet in workbook}
        finally:
            workbook.close()
    metadata, rows = [], []
    for sheet, cells_list in sheets.items():
        kind = None
        for index, cells in enumerate(cells_list, 1):
            header = _kind(cells)
            if header:
                kind = header
            elif kind and len(cells) >= max(LAYOUTS[kind]) + 1 and cells[LAYOUTS[kind][0]]:
                rows.append((kind, f"{sheet} row {index}", cells))
                if "closing balance" in clean(cells[0]).lower():
                    metadata.append(clean(cells[0]))
            elif cells and cells[0]:
                metadata.append(clean(cells[0]))
    return metadata, rows, "text"

def mode_of(narration, ref):
    text = narration.upper()
    if "ATM" in text and re.search(r"\b(?:CASH|WDL|WITHDRAWAL)\b", text):
        return "ATM"
    if re.search(r"\b(?:CHEQUE|CHQ|SELF)\b", text):
        return "CHEQUE"
    for mode in ("IMPS", "UPI", "NEFT", "RTGS", "SWIFT", "ACH", "NACH"):
        if mode in text:
            return mode
    if re.match(r"[A-Z]{4}N", ref):
        return "NEFT"
    if re.match(r"[A-Z]{4}R", ref):
        return "RTGS"
    return "OTHER"

def counterparty_of(narration, ref, layout):
    text = re.sub(r"^(?:BY|TO)\s+TRANSFER[- ]+", "", narration, flags=re.I)
    handles = re.findall(r"[a-z0-9._-]+@[a-z][a-z0-9.-]+", text, re.I)
    if handles:
        return handles[0].lower().rstrip(".-")
    if "/" in text or ":" in text or "*" in text:
        parts = [part.strip(" -") for part in re.split(r"[/:\*]", text) if part.strip(" -")]
        if layout == "kotak" and text.startswith("UPI/") and len(parts) > 2:
            return parts[1]
        for index, part in enumerate(parts):
            if utr_value(part) == ref and ref:
                candidates = [p for p in parts[index + 1:] if re.search(r"[A-Za-z]", p)
                              and not re.fullmatch(r"(?:XX+\d+|[A-Z]{4}0\w{6}|UPI|P2P|P2A|DR|CR|DEPOSIT|PAYMENT|BILL|GOODS|SETTLE|ADVANCE)", p, re.I)]
                if candidates:
                    return candidates[0]
    if "-" in text:
        parts = [p.strip() for p in text.split("-") if p.strip()]
        for part in parts[1:]:
            if re.fullmatch(r"[A-Za-z][A-Za-z .&]+", part) and len(part) >= 5:
                return part
    if ref:
        tail = text.partition(ref)[2].strip(" -/*:")
        if tail:
            return tail[:80]
    return text[:100] or "Unknown counterparty"

def _metadata(lines, path):
    text = "\n".join(lines)
    def find(pattern, default=""):
        match = re.search(pattern, text, re.I | re.M)
        return clean(match.group(1)) if match else default
    account = find(r"^Account\s+(?:Number|No\.?)\s*:\s*([0-9]{8,24})")
    if not account:
        raise ValueError("Missing account number in statement header")
    opening_text = find(r"^Opening\s+Balance\s*:\s*([(\d.,\-]+(?:\s+(?:Cr|Dr)\.?)?)")
    closing_text = find(r"^Closing\s+Balance\s*:\s*([(\d.,\-]+(?:\s+(?:Cr|Dr)\.?)?)")
    period_text = find(r"^Statement\s+Period\s*:\s*(\d{2}-\d{2}-\d{4})")
    bank = find(r"^(.+?)\s*(?:\(DEMO\)\s*[-–]?\s*|[-–]\s*)Statement of Account", path.stem.split("_")[0])
    owner = find(r"^Account\s+Name\s*:\s*(.+)")
    ifsc = find(r"^IFSC\s*:\s*([A-Z0-9]+)")
    return (account, bank, owner, ifsc, money(opening_text) if opening_text else None,
            money(closing_text) if closing_text else None, time_value(period_text)[0] if period_text else None)

def _digit_difference(left, right):
    a, b = str(left), str(right)
    return abs(len(a) - len(b)) + sum(x != y for x, y in zip(a[::-1], b[::-1]))

def reconcile(rows, opening, closing, ocr_options=None):
    """Restore an unambiguous running-balance order within statement days."""
    by_opening = defaultdict(list)
    for row in rows:
        by_opening[row.balance - row.signed].append((0, row, row))
        if ocr_options and row.source in ocr_options:
            amounts, balances = ocr_options[row.source]
            for signed in {row.signed, *amounts}:
                for balance in {row.balance, *balances}:
                    if (signed, balance) != (row.signed, row.balance):
                        cost = int(signed != row.signed) + int(balance != row.balance)
                        if _digit_difference(abs(signed), abs(row.signed)) <= 2 and _digit_difference(balance, row.balance) <= 2:
                            by_opening[balance - signed].append(
                                (cost, row, replace(row, signed=signed, balance=balance, method="ocr_reconciled")))
    chronological = sorted(rows, key=lambda row: (row.day, row.time, row.order))
    current = opening
    ordered, issues = [], []
    pending = set(rows)
    cursor = 0
    while pending:
        while chronological[cursor] not in pending:
            cursor += 1
        first = chronological[cursor]
        # Posting date and ledger order can diverge across adjacent days.
        # Keep the recorded date intact and follow a supported balance link.
        compatible = [(cost, original, variant) for cost, original, variant in by_opening[current]
                      if original in pending and (original.day - first.day).days <= 1]
        if compatible:
            def closes_cycle(item):
                """Consume a supported round trip before taking an irreversible branch."""
                _, used, starting = item
                visited, queue = set(), deque([starting.balance])
                while queue:
                    balance = queue.popleft()
                    if balance == current:
                        return True
                    if balance in visited:
                        continue
                    visited.add(balance)
                    queue.extend(candidate.balance for cost, original, candidate in by_opening[balance]
                                 if not cost and original != used and original in pending and
                                 0 <= (original.day - first.day).days <= 1)
                return False
            _, original, row = min(compatible, key=lambda item: (
                item[0], not closes_cycle(item) if len(compatible) > 1 else False,
                item[1].day, item[1].time, item[1].order, item[2].balance))
        else:
            supported = []
            if ocr_options:
                for candidate in pending:
                    if (candidate.day - first.day).days > 0 or not candidate.method.startswith("ocr"):
                        continue
                    derived = current + candidate.signed
                    if _digit_difference(derived, candidate.balance) != 1:
                        continue
                    continuation = [other for cost, other, _ in by_opening[derived]
                                    if not cost and other != candidate and other in pending and
                                    0 <= (other.day - candidate.day).days <= 1]
                    if continuation:
                        supported.append((candidate, derived))
            if len(supported) == 1:
                original, derived = supported[0]
                row = replace(original, balance=derived, method="ocr_reconciled")
            else:
                original = row = first
                issues.append(f"{row.source}: running balance discontinuity of {row.balance - row.signed - current} paise")
        current = row.balance
        ordered.append(replace(row, order=len(ordered)))
        pending.remove(original)
    if closing is not None and closing != current:
        issues.append(f"Closing balance differs by {closing - current} paise")
    return ordered, issues

def parse_statement(path):
    path = Path(path)
    if path.suffix.lower() == ".csv":
        wallet = _wallet_csv(path)
        if wallet is not None:
            return wallet
    meta, raw, method = _table_rows(path)
    account, bank, owner, ifsc, opening, closing, start = _metadata(meta, path)
    rows, issues, ocr_options = [], [], {}
    for layout, location, cells in raw:
        dt_idx, narr_idx, ref_idx, dr_idx, cr_idx, bal_idx = LAYOUTS[layout]
        if len(cells) <= max(LAYOUTS[layout]) or not re.match(r"\d", clean(cells[dt_idx])):
            if method == "ocr":
                issues.append(f"{path.name} / {location}: unreadable transaction date")
            continue
        source = f"{path.name} / {location}"
        try:
            stamp, precision = time_value(cells[dt_idx])
            narration = clean(cells[narr_idx])
            ref = utr_value(cells[ref_idx]) or utr_value(narration)
            debit, credit = money(cells[dr_idx]), money(cells[cr_idx])
            if min(debit, credit) < 0 or (bool(debit) == bool(credit)):
                raise ValueError("Expected exactly one nonzero debit or credit")
            if not clean(cells[bal_idx]):
                raise ValueError("Missing recorded balance")
            rows.append(Row(account, stamp, precision, credit - debit, money(cells[bal_idx]), ref,
                            narration, counterparty_of(narration, ref, layout), mode_of(narration, ref),
                            source, len(rows), method))
            if method == "ocr":
                values = [[money(cell) for cell in cells[index::3] if cell] for index in (7, 8, 9)]
                amounts = [-value for value in values[0]] if debit else values[1]
                ocr_options[source] = (amounts, values[2])
        except (ValueError, IndexError) as error:
            issues.append(f"{source}: {error}")
    if not rows:
        raise ValueError(f"No parsable statement rows. {'; '.join(issues[:3])}")
    if opening is None:
        opening = rows[0].balance - rows[0].signed
        issues.append("Opening balance missing; estimated from first row")
    if closing is None:
        if method == "ocr":
            issues.append("Printed closing balance was not independently readable")
        else:
            closing = opening + sum(row.signed for row in rows)
    ordered, reconcile_issues = reconcile(rows, opening, closing, ocr_options)
    if closing is None:
        closing = ordered[-1].balance
    return Statement(account, bank, owner, ifsc, opening, closing, ordered, path.name,
                     issues + reconcile_issues, start)

def _wallet_csv(path):
    required = {"account", "timestamp", "direction", "amount", "balance", "counterparty"}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        source_rows = csv.DictReader(handle)
        headers = {clean(name).lower() for name in source_rows.fieldnames or ()}
        if not required <= headers:
            return None
        rows = []
        for index, record in enumerate(source_rows, 2):
            values = {clean(key).lower(): clean(value) for key, value in record.items() if key is not None}
            if not any(values.values()):
                continue
            source = f"{path.name} / CSV row {index}"
            account = values["account"]
            if not re.fullmatch(r"[a-zA-Z0-9@._-]{1,100}", account):
                raise ValueError(f"{source}: invalid wallet account")
            if rows and account != rows[0].account:
                raise ValueError(f"{source}: expected one wallet account per file")
            stamp, precision = time_value(values["timestamp"], UTC)
            direction = values["direction"].lower()
            sign = {"cr": 1, "credit": 1, "dr": -1, "debit": -1}.get(direction)
            amount = money(values["amount"])
            if not sign or amount <= 0 or not values["balance"]:
                raise ValueError(f"{source}: direction, positive amount and balance are required")
            notes = values.get("narration", "")
            reference = values.get("utr", "") or values.get("reference", "")
            rows.append(Row(account, stamp, precision, sign * amount, money(values["balance"]),
                            utr_value(reference) or reference, notes, values["counterparty"], "WALLET",
                            source, len(rows)))
    if not rows:
        raise ValueError("Wallet export is empty")
    rows.sort(key=lambda row: (row.time, row.order))
    opening = rows[0].balance - rows[0].signed
    closing = rows[-1].balance
    ordered, issues = reconcile(rows, opening, closing)
    return Statement(rows[0].account, "Wallet export", "", "", opening, closing,
                     ordered, path.name, issues, rows[0].time)

def read_statements(folder):
    statements, errors = {}, []
    for path in sorted(Path(folder).iterdir()):
        if path.suffix.lower() not in {".xlsx", ".csv", ".pdf"} or not path.is_file():
            continue
        try:
            statement = parse_statement(path)
            if statement.account in statements:
                raise ValueError(f"Duplicate account statement for {statement.account}")
            statements[statement.account] = statement
        except (ValueError, OSError) as error:
            errors.append({"file": path.name, "error": str(error)})
    return statements, errors

def read_claims(folder):
    claims = []
    for path in sorted(Path(folder).glob("complaint*.md")):
        text = path.read_text(encoding="utf-8-sig")
        ack = re.search(r"Complaint\s+(\d+)", text).group(1)
        account = re.search(r"\*\*Victim account:\*\*.*?(\d{8,24})", text).group(1)
        for number, line in enumerate(text.splitlines(), 1):
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if len(cells) < 6 or not cells[0].isdigit():
                continue
            stamp, _ = time_value(cells[1])
            claims.append(Claim(ack, account, stamp, utr_value(cells[3]), money(cells[4]),
                                cells[5], f"{path.name} / line {number}"))
    return claims
