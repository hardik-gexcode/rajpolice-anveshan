"""Independent time-blocked synthetic behavior for reproducible model checks."""
from datetime import datetime, timedelta
import random

from .risk import analyze
from .types import IST, Row, Statement, Transfer

def generate(config):
    rng = random.Random(config["seed"])
    first = datetime(2023, 1, 1, tzinfo=IST)
    for group_index in range(config["ml"]["case_count"]):
        start = first + timedelta(days=120 * group_index)
        end = start + timedelta(days=100)
        statements, events, labels = {}, [], {}
        for index in range(16):
            account = f"account-{group_index}-{index}"
            label = rng.random() < (0.23 if group_index < config["ml"]["case_count"] * .8 else .19)
            # Behavior overlaps deliberately across classes and changes over time.
            styles = ("mixed", "pass", "cash", "retail") if label else ("retail", "vendors", "mixed", "pass")
            probs = (30, 37, 23, 10) if label else (40, 38, 14, 8)
            style = rng.choices(styles, probs, k=1)[0]
            start_idle = rng.randrange(0, 13)
            if rng.random() < (.11 if label else .04):
                start_idle = rng.randint(75, 94)
            days = sorted(rng.sample(range(start_idle, 100), min(26, 100 - start_idle)))
            amount_balance = rng.randrange(100_000, 5_000_000)
            opening = amount_balance
            rows = []
            counterpart_pool = [f"beneficiary-{i}" for i in range(rng.randint(3, 11))]
            def record(time, amount, party, mode, inbound):
                nonlocal amount_balance
                signed = amount if inbound else -amount
                if not inbound and amount > amount_balance:
                    return
                amount_balance += signed
                date_only = rng.random() < .16
                time = time.replace(hour=0, minute=0) if date_only else time
                event_id = f"{account}-{len(rows)}"
                row = Row(account, time, "date" if date_only else "minute", signed, amount_balance,
                          "", "", party, mode, event_id, len(rows))
                rows.append(row)
                events.append(Transfer(event_id, party if inbound else account, account if inbound else party,
                                       amount, time, row.precision, "", mode, "", [event_id],
                                       None if inbound else row, row if inbound else None,
                                       exit="ATM" if mode == "ATM" else None))
            for day in days:
                t = start + timedelta(days=day, minutes=rng.randint(480, 1000))
                n = rng.randint(4, 20) if style == "retail" else rng.randint(1, 5)
                if style == "vendors":
                    n = rng.randint(1, 2)
                for slot in range(n):
                    if style == "retail":
                        amount = 100 * rng.randrange(20, 2400)
                    elif style == "vendors":
                        amount = rng.randrange(5, 61) * 1_000_000
                    else:
                        amount = rng.randrange(1_000, 9_000_000)
                    direction_bias = .74 if style in {"pass", "cash"} else .51
                    local = t + timedelta(minutes=slot * 4)
                    if rng.random() < direction_bias:
                        record(local, amount, f"payer-{rng.randrange(90 if style == 'retail' else 24)}", "UPI", True)
                        if rng.random() < (.69 if style in {"pass", "cash"} else .22):
                            gross = int(amount * rng.uniform(.47, 1.03))
                            if style == "vendors":
                                gross = max(1_000_000, gross // 1_000_000 * 1_000_000)
                            mode = "ATM" if style == "cash" and rng.random() < .70 else rng.choice(("UPI", "IMPS", "NEFT"))
                            delay = rng.randint(3, 74) if style in {"pass", "cash"} else rng.randint(80, 1450)
                            record(local + timedelta(minutes=delay), gross, rng.choice(counterpart_pool), mode, False)
                    else:
                        record(local, amount, rng.choice(counterpart_pool), "RTGS" if style == "vendors" else "UPI", False)
            labels[account] = int(label)
            statements[account] = Statement(account, "Synthetic bank", "", "", opening, amount_balance,
                                            rows, account, period_start=start)
        for result in analyze(statements, events, config["rules"], as_of=end):
            yield {"case": f"synthetic-{group_index:03d}", "as_of": end.isoformat(),
                   "features": result["features"], "label": labels[result["account"]]}
