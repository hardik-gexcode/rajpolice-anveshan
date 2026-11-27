from bisect import bisect_right
from collections import defaultdict
from datetime import timedelta
import hashlib
import heapq
import re

from .types import IST, Transfer

def _key(row):
    return row.account, row.order

def _id(row):
    return hashlib.sha256(f"{row.source}|{row.account}|{row.order}".encode()).hexdigest()[:18]

def classify_exit(row):
    if row.mode == "ATM":
        atm = re.search(r"\b([A-Z]{3})([0O]\d{3})\b", row.narration, re.I)
        return "ATM", f"atm:{atm[1].upper() + atm[2].upper().replace('O', '0') if atm else 'unknown'}"
    if row.mode == "CHEQUE":
        return "CHEQUE", "exit:cheque"
    if re.search(r"\b(?:CRYPTO|USDT|VASP|BINANCE|WAZIRX|COINDCX|P2P[- ](?:BUY|SELL))\b", row.narration, re.I):
        return "CRYPTO_P2P", f"crypto:{row.counterparty.casefold()}"
    if re.search(r"\b(?:JEWEL\w*|GOLD SHOP)\b", row.narration, re.I):
        return "UNOBSERVED_MERCHANT", f"merchant:{row.counterparty.casefold()}"
    return "UNOBSERVED", f"external:{row.counterparty.casefold()}"

def _anchors(observations):
    anchors = defaultdict(dict)
    for entry in observations:
        if entry.kind == "Money Transfer to" and entry.outbound_utr and entry.time and entry.receiver:
            key = (entry.account, entry.outbound_utr, entry.amount)
            anchors[key][entry.receiver, entry.time] = entry
    return anchors

def _cash_anchors(rows, observations):
    posted, reference = defaultdict(list), defaultdict(dict)
    for row in rows:
        if row.signed < 0 and row.mode in {"ATM", "CHEQUE"}:
            kind, location = classify_exit(row)
            key = (row.account, row.day, -row.signed, kind, location.split(":")[1] if kind == "ATM" else "")
            posted[key].append(row)
    for item in observations:
        if item.kind not in {"Withdrawal through ATM", "Cash Withdrawal through Cheque"} or not item.time:
            continue
        kind = "ATM" if item.kind == "Withdrawal through ATM" else "CHEQUE"
        key = (item.account, item.time.astimezone(IST).date(), item.amount, kind,
               item.identifier if kind == "ATM" else "")
        reference[key][item.time] = item
    # A complete same-day tuple lets the reconciled row order align with
    # the bank's observed clocks. Sparse or conflicting reference groups
    # stay date-only.
    result = {}
    for key, legs in posted.items():
        matches = reference.get(key, {})
        if len(legs) == len(matches):
            result.update((_key(row), matches[stamp])
                          for row, stamp in zip(sorted(legs, key=lambda r: r.order), sorted(matches)))
    return result

def _exact_partner(row, opposite):
    candidates = [other for other in opposite if other.account != row.account and
                  abs((other.day - row.day).days) <= 1]
    if len(candidates) == 1:
        return candidates[0]
    same_day = [other for other in candidates if row.day == other.day]
    return same_day[0] if len(same_day) == 1 else None

def build_transfers(statements, claims, observations=()):
    rows = [row for statement in statements.values() for row in statement.rows]
    debits, credits = defaultdict(list), defaultdict(list)
    for row in rows:
        index = debits if row.signed < 0 else credits
        if row.utr:
            index[row.utr, abs(row.signed)].append(row)
    anchors = _anchors(observations)
    cash_anchors = _cash_anchors(rows, observations)
    claims_by_key = {(c.account, c.utr, c.amount): c for c in claims}
    used_credit = set()
    transfers, diagnostics = [], []

    def event(debit, credit, anchor=None):
        primary = debit or credit
        amount = abs(primary.signed)
        claim = claims_by_key.get((primary.account, primary.utr, amount)) if debit else None
        evidence = [row.source for row in (debit, credit) if row]
        if anchor:
            evidence.append(anchor.source)
        if claim:
            evidence.append(claim.source)
        exact = [row for row in (debit, credit) if row and row.precision != "date"]
        if exact:
            observed = exact[0]
            time, precision = observed.time, observed.precision
        elif anchor:
            time, precision = anchor.time, anchor.precision
        elif claim:
            time, precision = claim.time, "minute"
        else:
            time, precision = primary.time, "date"
        if claim and abs(time - claim.time) > timedelta(minutes=2) and precision != "date":
            diagnostics.append(f"Complaint and statement time differ for UTR {primary.utr}")
        sender = debit.account if debit else f"external:{primary.counterparty.casefold()}"
        status = "two_statement_legs" if debit and credit else "ncrp_corroboration" if anchor else "statement_only"
        if credit:
            receiver, exit_kind = credit.account, None
        elif anchor and anchor.receiver and anchor.receiver not in statements and anchor.kind == "Money Transfer to":
            exit_kind, _ = classify_exit(primary)
            receiver = anchor.receiver
        elif anchor and anchor.receiver and anchor.kind == "Money Transfer to":
            receiver, exit_kind = anchor.receiver, "MISSING_CREDIT_LEG"
        else:
            exit_kind, receiver = classify_exit(primary)
        if not credit and claim and status == "statement_only":
            account_match = re.search(r"\bA/c\s+(\d+)", claim.beneficiary, re.I)
            if account_match:
                receiver, exit_kind = account_match[1], "MISSING_CREDIT_LEG"
            status = "complaint_and_statement"
        transfers.append(Transfer(_id(primary), sender, receiver, amount, time, precision,
                                  primary.utr, primary.mode, primary.narration, evidence,
                                  debit, credit, status, exit_kind, claim))

    for debit in (row for row in rows if row.signed < 0):
        key = (debit.utr, -debit.signed)
        candidates = [row for row in credits.get(key, ()) if _key(row) not in used_credit]
        credit = _exact_partner(debit, candidates) if debit.utr else None
        if credit and _exact_partner(credit, debits[key]) != debit:
            credit = None
        matches = anchors.get((debit.account, debit.utr, -debit.signed), {})
        plausible = [entry for entry in matches.values()
                     if abs((entry.time.astimezone(IST).date() - debit.day).days) <= 1
                     and (credit is None or entry.receiver == credit.account)]
        anchor = plausible[0] if len(plausible) == 1 else cash_anchors.get(_key(debit))
        if credit:
            used_credit.add(_key(credit))
        event(debit, credit, anchor)
    for credit in (row for row in rows if row.signed > 0 and _key(row) not in used_credit):
        event(None, credit)
    matched_claims = {transfer.claim for transfer in transfers if transfer.claim}
    for claim in claims:
        if claim not in matched_claims:
            diagnostics.append(f"No verified debit for reported UTR {claim.utr} ({claim.ack})")
    return transfers, diagnostics

def ledger_order(transfers):
    """Linearize account balance chains. Prefer observed clocks as tie-breakers."""
    accounts = defaultdict(list)
    for index, event in enumerate(transfers):
        for row in (event.debit, event.credit):
            if row:
                accounts[row.account].append((row.order, index))
    outgoing = [set() for _ in transfers]
    incoming = [set() for _ in transfers]
    for rows in accounts.values():
        order = [index for _, index in sorted(rows)]
        for left, right in zip(order, order[1:]):
            if left != right:
                outgoing[left].add(right)
                incoming[right].add(left)

    # Use dated anchors as lower bounds for date-only transactions when
    # the preceding event from that statement gives a tighter bound.
    lower = [event.time for event in transfers]
    for rows in accounts.values():
        latest = None
        for _, index in sorted(rows):
            if latest is not None and transfers[index].precision == "date":
                lower[index] = max(lower[index], latest)
            if transfers[index].precision != "date":
                latest = transfers[index].time if latest is None else max(transfers[index].time, latest)
    def priority(index):
        return lower[index], transfers[index].time, transfers[index].id, index

    ready = [priority(index) for index, edges in enumerate(incoming) if not edges]
    heapq.heapify(ready)
    pending = set(range(len(transfers)))
    ordered = []
    diagnostics = []
    while pending:
        if ready:
            index = heapq.heappop(ready)[-1]
            if index not in pending:
                continue
        else:
            index = min(pending, key=priority)
            current = transfers[index]
            conflict = ", ".join(f"{transfers[x].utr or transfers[x].id} [{' | '.join(transfers[x].evidence)}]"
                                 for x in sorted(incoming[index] & pending))
            diagnostics.append(f"Conflicting ledger order around {current.utr or current.id} "
                               f"[{' | '.join(current.evidence)}] (predecessors {conflict})")
        pending.remove(index)
        ordered.append(transfers[index])
        for successor in outgoing[index] & pending:
            incoming[successor].discard(index)
            if not incoming[successor]:
                heapq.heappush(ready, priority(successor))
    return ordered, diagnostics
