from dataclasses import dataclass
from pathlib import Path
import re

from openpyxl import load_workbook

from .types import clean, money, time_value, utr_value

@dataclass(frozen=True)
class Observation:
    ack: str
    account: str
    inbound_utr: str
    receiver: str
    outbound_utr: str
    amount: int
    disputed: int | None
    time: object
    precision: str
    layer: int | None
    kind: str
    identifier: str
    source: str

def read_ncrp(folder, *, attribution=False):
    """Read bank-reported actions. Disputed shares are an evaluator-only field."""
    seen = set()
    records = []
    paths = sorted(Path(folder).glob("*.xlsx"), key=lambda p: (not p.name.lower().startswith("bankaction"), p.name))
    for path in paths:
        book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
        try:
            for sheet in book:
                iterator = iter(sheet.values)
                headers = [clean(v) for v in next(iterator, ())]
                for line, cells in enumerate(iterator, 2):
                    row = dict(zip(headers, cells))
                    def field(*names):
                        return next((clean(row[n]) for n in names if clean(row.get(n))), "")
                    ack = field("Acknowledgement No.")
                    if not ack:
                        continue
                    stamp = field("Transaction Date", "Withdrawal Date & Time", "Put on hold Date",
                                  "Withdrawal Date", "Date")
                    time, precision = time_value(stamp) if stamp else (None, "unknown")
                    amount = money(field("Transaction Amount", "Withdrawal Amount", "Put on hold Amount"))
                    value = field("Disputed Amount", "Put on hold Amount") if attribution else ""
                    identifier = field("ATM ID", "Cheque No")
                    identifier = re.sub(r"^ATM ID\s*:-\s*", "", identifier).upper()
                    observation = Observation(
                        ack, field("Account No./ (Wallet /PG/PA) Id", "Account No."),
                        utr_value(field("Transaction Id / UTR Number")),
                        field("Account No"), utr_value(field("Transaction ID / UTR Number")),
                        amount, money(value) if value else None, time, precision,
                        int(field("Layer")) if field("Layer").isdigit() else None,
                        sheet.title, identifier, f"{path.name} / {sheet.title} row {line}",
                    )
                    key = tuple(vars(observation).values())[:-1]
                    if key not in seen:
                        seen.add(key)
                        records.append(observation)
        finally:
            book.close()
    return records
