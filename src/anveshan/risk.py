from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import timedelta
from itertools import accumulate
from statistics import median

from .types import IST

FEATURES = (
    "credit_count", "debit_count", "credit_paise", "debit_paise", "unique_senders",
    "unique_beneficiaries", "credit_to_debit_ratio", "small_credit_share", "round_debit_share",
    "atm_debit_share", "max_idle_days", "max_exact_out_ratio", "matched_in_degree",
    "matched_out_degree", "exact_time_share", "rule_score", "daily_throughput",
    "rapid_credit_share", "next_debit_minutes", "median_credit_paise",
    "active_day_credit_density", "beneficiary_concentration",
)

DESCRIPTIONS = {
    "RAPID": "Material credit followed by substantial outflow in the configured time window.",
    "FANIN": "Many low-value credits from distinct counterparties in one observed window.",
    "ROUND": "Repeated large transfers in configured round increments.",
    "DORMANT": "Observed inactivity before a substantial credit or a supplied reactivation record.",
    "FANOUT": "Transfers from one account to several beneficiaries in a short observed window.",
    "REPEAT": "A beneficiary appeared on repeated payment transactions.",
    "CASHOUT": "ATM cash withdrawal followed a credit inside the configured time window.",
    "CONVERGE": "Receives funds from multiple independently flagged pass-through accounts.",
    "EXIT": "A large payment references a wallet or crypto exit outside the observed ledger.",
}

def _group(events):
    inbound, outbound = defaultdict(list), defaultdict(list)
    for event in events:
        if event.credit:
            inbound[event.receiver].append(event)
        if event.debit:
            outbound[event.sender].append(event)
    return inbound, outbound

def analyze(statements, events, rules, *, as_of=None, simulated_reactivation=None):
    """Score account evidence available at the specified observation cut-off."""
    if as_of is not None:
        events = [event for event in events if event.time <= as_of and
                  (event.precision != "date" or event.time + timedelta(days=1) <= as_of)]
    inbound, outbound = _group(events)
    result = {}
    for account, statement in sorted(statements.items()):
        credits = sorted(inbound[account], key=lambda e: (e.time, e.id))
        debits = sorted(outbound[account], key=lambda e: (e.time, e.id))
        exact_in = [e for e in credits if e.precision != "date"]
        exact_out = [e for e in debits if e.precision != "date"]
        debit_times = [event.time for event in exact_out]
        cumulative = list(accumulate((event.amount for event in exact_out), initial=0))
        atm = [event for event in exact_out if event.mode == "ATM"]
        atm_times = [event.time for event in atm]
        material_count = rapid_count = 0
        next_delays = []
        signals = {}
        def hit(name, matches, basis="observed_time", sources=()):
            if name not in signals:
                signals[name] = {"code": name, "weight": rules["weights"][name],
                                 "description": DESCRIPTIONS[name], "basis": basis,
                                 "transaction_ids": list(dict.fromkeys(e.id for e in matches)),
                                 "evidence": sorted(set(sources) | {ref for e in matches for ref in e.evidence})}

        rapid_ratio = 0.0
        rapid_window = timedelta(minutes=rules["rapid_minutes"])
        cash_window = timedelta(minutes=rules["cashout_minutes"])
        for credit in exact_in:
            start = bisect_right(debit_times, credit.time)
            if credit.amount >= rules["rapid_min_rupees"] * 100:
                material_count += 1
                end = bisect_right(debit_times, credit.time + rapid_window, lo=start)
                ratio = (cumulative[end] - cumulative[start]) / credit.amount
                rapid_ratio = max(rapid_ratio, ratio)
                if start < len(exact_out):
                    next_delays.append(min(24 * 60, (debit_times[start] - credit.time).total_seconds() / 60))
                if ratio >= rules["rapid_fraction"]:
                    rapid_count += 1
                    if "RAPID" not in signals:
                        hit("RAPID", [credit, *exact_out[start:end]])
            if "CASHOUT" not in signals:
                begin = bisect_right(atm_times, credit.time)
                end = bisect_right(atm_times, credit.time + cash_window, lo=begin)
                if end > begin:
                    hit("CASHOUT", [credit, *atm[begin:end]])

        small = [event for event in credits if event.amount < rules["small_credit_rupees"] * 100]
        small_days = defaultdict(list)
        for event in small:
            small_days[event.time.astimezone(IST).date()].append(event)
        for same_day in small_days.values():
            if len({event.sender for event in same_day}) >= rules["fanin_count"]:
                hit("FANIN", same_day, "calendar_day")
                break
        rounded = [e for e in debits if e.mode in {"UPI", "IMPS", "NEFT", "RTGS"} and
                   e.amount >= rules["round_min_rupees"] * 100 and
                   not e.amount % (rules["round_increment_rupees"] * 100)]
        if len(rounded) >= rules["round_count"]:
            hit("ROUND", rounded, "recorded_amounts")

        credit_ids = {event.id for event in credits}
        previous = statement.period_start
        max_idle = 0
        for event in sorted(credits + debits, key=lambda value: value.time):
            gap = (event.time - previous).days if previous and event.time > previous else 0
            max_idle = max(max_idle, gap)
            if (event.id in credit_ids and gap >= rules["dormant_days"] and
                    event.amount >= rules["dormant_min_rupees"] * 100):
                hit("DORMANT", [event], "observed_statement_history")
            previous = event.time
        if simulated_reactivation and account in simulated_reactivation:
            stamp, source = simulated_reactivation[account]
            if as_of is None or stamp <= as_of:
                nearby = sorted((e for e in credits if abs(e.time - stamp) <= timedelta(days=2)),
                                key=lambda e: abs(e.time - stamp))
                hit("DORMANT", nearby[:3], "simulated_lawful_response", [source])

        fanout_window = timedelta(minutes=rules["fanout_minutes"])
        for debit in exact_out:
            begin = bisect_left(debit_times, debit.time)
            end = bisect_right(debit_times, debit.time + fanout_window, lo=begin)
            near = [x for x in exact_out[begin:end] if not x.exit]
            if len({event.receiver for event in near}) >= rules["fanout_count"]:
                hit("FANOUT", near)
                break
        repeated = defaultdict(list)
        for event in debits:
            if event.mode in {"UPI", "IMPS", "NEFT", "RTGS"}:
                repeated[event.receiver].append(event)
            if (event.exit == "CRYPTO_P2P" or event.receiver.startswith("wallet:")) and event.amount >= rules["exit_min_rupees"] * 100:
                hit("EXIT", [event], "recorded_counterparty")
        largest = max(repeated.values(), key=len, default=[])
        if len(largest) >= rules["repeat_count"]:
            hit("REPEAT", largest[:8], "recorded_counterparty")

        incoming_amount = sum(e.amount for e in credits)
        outgoing_amount = sum(e.amount for e in debits)
        daily = defaultdict(lambda: [0, 0])
        for side, transactions in enumerate((credits, debits)):
            for event in transactions:
                daily[event.time.astimezone(IST).date()][side] += event.amount
        volume = [min(paid, received) / max(paid, received) for paid, received in daily.values() if paid or received]
        vector = [
            len(credits), len(debits), incoming_amount, outgoing_amount,
            len({e.sender for e in credits}), len({e.receiver for e in debits}),
            outgoing_amount / max(incoming_amount, 1), len(small) / max(len(credits), 1),
            len(rounded) / max(len(debits), 1), len([e for e in debits if e.mode == "ATM"]) / max(len(debits), 1),
            max_idle, min(rapid_ratio, 5), len({e.sender for e in credits if e.debit}),
            len({e.receiver for e in debits if e.credit}),
            (len(exact_in) + len(exact_out)) / max(len(credits) + len(debits), 1), 0,
            median(volume) if volume else 0,
            rapid_count / max(material_count, 1), median(next_delays) if next_delays else 24 * 60,
            median([item.amount for item in credits]) if credits else 0,
            len(credits) / max(sum(received > 0 for received, _ in daily.values()), 1),
            len(largest) / max(len(debits), 1),
        ]
        result[account] = {"account": account, "bank": statement.bank, "owner": statement.owner,
                           "signals": signals, "features": vector, "statement_issues": len(statement.issues)}

    for account, row in result.items():
        by_sender = {e.sender: e for e in inbound[account]
                     if e.sender in result and "RAPID" in result[e.sender]["signals"]}
        if len(by_sender) >= 2:
            matches = list(by_sender.values())
            row["signals"]["CONVERGE"] = {
                "code": "CONVERGE", "weight": rules["weights"]["CONVERGE"],
                "description": DESCRIPTIONS["CONVERGE"], "basis": "verified_statement_links",
                "transaction_ids": [e.id for e in matches],
                "evidence": sorted({ref for e in matches for ref in e.evidence}),
            }
        score = min(100, sum(signal["weight"] for signal in row["signals"].values()))
        row["features"][FEATURES.index("rule_score")] = score
        band = next((name.title() for name in ("high", "medium", "watch") if score >= rules[name]), "Low")
        row.update(score=score, band=band, flagged=score >= rules["medium"],
                   signals=list(row["signals"].values()))
    return sorted(result.values(), key=lambda row: (-row["score"], row["account"]))
