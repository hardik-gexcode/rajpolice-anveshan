from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import re

IST = timezone(timedelta(hours=5, minutes=30), "IST")
UTC = timezone.utc

def clean(value):
    return "" if value is None else " ".join(str(value).split())

def money(value):
    text = clean(value).replace(",", "").replace("₹", "")
    if text in {"", "-", "—"}:
        return 0
    if re.search(r"\s+dr\.?$", text, re.I):
        text = "-" + text.split()[0].lstrip("-")
    text = re.sub(r"\s+cr\.?$", "", text, flags=re.I)
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    try:
        paise = Decimal(text) * 100
        if not paise.is_finite() or paise != paise.to_integral_value():
            raise ValueError(f"Invalid paise precision: {value!r}")
        return int(paise)
    except InvalidOperation as error:
        raise ValueError(f"Invalid money value: {value!r}") from error

def time_value(value, default_tz=IST):
    if isinstance(value, datetime):
        time = value
        precision = "date" if not (value.hour or value.minute or value.second) else "second"
    else:
        value = clean(value)
        value = re.sub(r":\s*(AM|PM)$", r" \1", value, flags=re.I)
        try:
            time = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            for fmt in (
                "%d/%m/%Y %I:%M:%S %p", "%d/%m/%Y %I:%M %p",
                "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M",
                "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M",
                "%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d %b %Y",
            ):
                try:
                    time = datetime.strptime(value, fmt)
                    break
                except ValueError:
                    continue
            else:
                raise ValueError(f"Unrecognized date/time: {value!r}")
        clock = re.search(r"(?:T|\s)\d{2}:\d{2}(:\d{2})?", value)
        precision = "date" if not clock else "second" if clock[1] else "minute"
    return time.replace(tzinfo=time.tzinfo or default_tz).astimezone(UTC), precision

UTR_RE = re.compile(r"(?<![A-Z0-9])(?:[A-Z]{4}R\d{17}|[A-Z]{4}N\d{11}|(?:0{1,4})?\d{12})(?![A-Z0-9])", re.I)

def utr_value(value):
    match = UTR_RE.search(clean(value))
    if not match:
        return ""
    ref = match.group().upper()
    return ref[-12:] if ref.isdigit() else ref

@dataclass(frozen=True)
class Row:
    account: str
    time: datetime
    precision: str
    signed: int
    balance: int
    utr: str
    narration: str
    counterparty: str
    mode: str
    source: str
    order: int
    method: str = "text"

    @property
    def day(self):
        return self.time.astimezone(IST).date()

@dataclass
class Statement:
    account: str
    bank: str
    owner: str
    ifsc: str
    opening: int
    closing: int
    rows: list[Row]
    source: str
    issues: list[str] = field(default_factory=list)
    period_start: datetime | None = None

@dataclass(frozen=True)
class Claim:
    ack: str
    account: str
    time: datetime
    utr: str
    amount: int
    beneficiary: str
    source: str

@dataclass
class Transfer:
    id: str
    sender: str
    receiver: str
    amount: int
    time: datetime
    precision: str
    utr: str
    mode: str
    narration: str
    evidence: list[str]
    debit: Row | None = None
    credit: Row | None = None
    strength: str = "statement_only"
    exit: str | None = None
    claim: Claim | None = None
