from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta

@dataclass
class Lot:
    amount: int
    origin: tuple | None = None
    layer: int = 0
    parent_utr: str = ""
    arrival: object = None
    precision: str = "date"

def _consume(lots, amount, rule):
    available = sum(lot.amount for lot in lots)
    amount = min(available, amount)
    if amount <= 0:
        return []
    if rule == "PRO":
        shares = [divmod(lot.amount * amount, available) for lot in lots]
        take = [quotient for quotient, _ in shares]
        residual = amount - sum(take)
        for index in sorted(range(len(lots)), key=lambda i: (-shares[i][1], i))[:residual]:
            take[index] += 1
    else:
        indices = range(len(lots)) if rule == "FIFO" else reversed(range(len(lots)))
        take = [0] * len(lots)
        for index in indices:
            if not amount:
                break
            quantity = min(lots[index].amount, amount)
            take[index] = quantity
            amount -= quantity
    attribution = []
    for lot, quantity in zip(lots, take):
        lot.amount -= quantity
        if quantity:
            attribution.append((lot, quantity))
    lots[:] = [lot for lot in lots if lot.amount]
    return attribution

def trace(statements, events, rule):
    if rule not in {"FIFO", "LIFO", "PRO"}:
        raise ValueError(f"Unknown tracing rule: {rule}")
    events = list(events)
    ledger = {key: [Lot(statement.opening)] if statement.opening > 0 else []
              for key, statement in statements.items()}
    allocations = defaultdict(list)
    terminal = defaultdict(lambda: defaultdict(int))
    seeded = {}
    deficits = defaultdict(int)
    victim_account = {(event.claim.ack, event.claim.utr): event.claim.account
                      for event in events if event.claim}
    uncertainty = 0
    for event in events:
        source = ledger.get(event.sender) if event.debit else None
        target = ledger.get(event.receiver) if event.credit else None
        portions, unmarked = [], event.amount
        if source is not None:
            funding = _consume(source, event.amount, rule)
            covered = sum(quantity for _, quantity in funding)
            if covered < event.amount:
                deficits[event.sender] += event.amount - covered
            for lot, quantity in funding:
                if lot.origin:
                    portions.append((lot, quantity))
                    unmarked -= quantity
        if event.claim:
            claim = event.claim
            root = (claim.ack, claim.utr)
            for lot, quantity in portions:
                terminal[lot.origin]["re_reported"] += quantity
            seeded[root] = event.amount
            portions = [(Lot(event.amount, root, 0), event.amount)]
            unmarked = 0
        if target is not None and unmarked:
            target.append(Lot(unmarked))
        onward = defaultdict(int)
        for lot, quantity in portions:
            if lot.origin is None:
                continue
            returned = event.claim is None and event.receiver == victim_account[lot.origin]
            dwell = None
            if lot.arrival and lot.precision != "date" and event.precision != "date":
                elapsed = event.time - lot.arrival
                if elapsed >= timedelta(0):
                    dwell = round(elapsed.total_seconds() / 60, 2)
            ack, origin_utr = lot.origin
            allocations[lot.origin].append({
                "event_id": event.id, "ack": ack, "victim_utr": origin_utr,
                "sender": event.sender, "receiver": event.receiver,
                "transfer_utr": event.utr, "parent_utr": lot.parent_utr, "layer": lot.layer,
                "gross_paise": event.amount, "traced_paise": quantity,
                "time": event.time.isoformat(), "precision": event.precision,
                "kind": "RETURN_TO_VICTIM" if returned else event.exit or "TRANSFER", "mode": event.mode,
                "dwell_minutes": dwell, "evidence": event.evidence, "strength": event.strength,
                "narration": event.narration,
            })
            if returned:
                terminal[lot.origin]["RETURN_TO_VICTIM"] += quantity
                if target is not None:
                    target.append(Lot(quantity))
            elif target is not None:
                onward[lot.origin, lot.layer + 1] += quantity
            else:
                terminal[lot.origin][event.exit or "UNOBSERVED"] += quantity
            uncertainty += event.precision == "date"
        if target is not None:
            target.extend(Lot(amount, origin, layer, event.utr, event.time, event.precision)
                          for (origin, layer), amount in onward.items())
    held = defaultdict(lambda: defaultdict(int))
    for account, lots in ledger.items():
        for lot in lots:
            if lot.origin:
                held[lot.origin][account] += lot.amount
    summaries = []
    for root, amount in sorted(seeded.items()):
        accounted = sum(held[root].values()) + sum(terminal[root].values())
        if amount != accounted:
            raise ArithmeticError(f"Attribution failed to conserve reported amounts for {root}")
        summaries.append({"ack": root[0], "victim_utr": root[1], "reported_paise": amount,
                          "held": dict(held[root]), "terminal": dict(terminal[root]),
                          "accounted_paise": accounted})
    return {"rule": rule, "roots": summaries,
            "edges": [edge for key in sorted(allocations) for edge in allocations[key]],
            "date_only_allocations": uncertainty, "unobserved_funding_paise": dict(deficits)}
