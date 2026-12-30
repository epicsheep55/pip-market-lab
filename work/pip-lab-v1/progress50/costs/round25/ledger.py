"""One hypothetical open position, exact micro-USDC cash, no execution or pricing."""
from copy import deepcopy
from pathlib import Path
from re import fullmatch
from runpy import run_path


HERE = Path(__file__).resolve().parent
START = 8_000_000


def _part(path, name):
    return run_path(str(HERE / path))[name]


validate = _part("churn/order.py", "validate")
total = _part("efficiency/charges.py", "total")
entry_decision = _part("impulse/entry.py", "entry_decision")
refund_decision = _part("range_room/reserve.py", "refund_decision")
failed_decision = _part("distance/failure.py", "failed_decision")
allocate = _part("reversal/disposal.py", "allocate")
reconcile = _part("breadth/balance.py", "reconcile")

FIELDS = {
    "buy": {"asset", "principal", "units", "fees", "rent"},
    "sell": {"asset", "units", "minimum", "fees"},
    "failed": {"side", "asset", "fees"},
    "missing": {"asset"},
    "refund": {"buy_id", "amount"},
}


def _validate_fields(e):
    kind = e["kind"]
    allowed = FIELDS[kind] | {"id", "at", "kind"}
    # A missing fee breakdown is an unknown cost, never a free event.
    if set(e) - allowed or (allowed - {"fees"}) - set(e):
        raise ValueError("unexpected or missing fields for " + kind)
    if "asset" in e and (type(e["asset"]) is not str or not fullmatch("[A-Z0-9]{1,16}", e["asset"])):
        raise ValueError("invalid asset label")
    if "buy_id" in e and (type(e["buy_id"]) is not str or not fullmatch("[A-Za-z0-9_-]{1,64}", e["buy_id"])):
        raise ValueError("invalid purchase id")
    if "side" in e and (type(e["side"]) is not str or e["side"] not in ("buy", "sell")):
        raise ValueError("invalid failed side")
    for key in ("units", "principal", "rent", "minimum", "amount"):
        value = e.get(key)
        if value is not None and (type(value) is not int or value < int(key in ("units", "amount"))):
            raise ValueError("invalid " + key)
    if "fees" not in allowed:
        return 0
    fee = total(e.get("fees"))
    if kind == "failed" and fee is not None:
        # Nothing filled, so no positive charge can be embedded in a fill.
        if any(type(f) is dict and f["units"] and f["included"] for f in e["fees"].values()):
            return None
    return fee


def simulate(events):
    """Apply a complete, ordered list of synthetic events. See Contract.md."""
    validate(events)
    charges = [_validate_fields(e) for e in events]
    cash = START
    fees = bought = proceeds = net = closed = failed = held = refunded = 0
    position = None
    reserves = {}
    rows = []
    frozen = None
    for e, charge in zip(events, charges, strict=True):
        before, prior_net = cash, net
        kind, at = e["kind"], e["at"]
        asset = e.get("asset")
        lot_id = position["buy_id"] if position else None
        paid = gross = deposit = returned = debit = 0
        if frozen is not None:
            status = "frozen"
        elif charge is None or ("units" in e and e["units"] is None):
            status = "unknown"
        elif kind == "buy":
            status = entry_decision(e["principal"], charge, e["rent"], cash)
            if position and status != "unknown":
                status = "busy"
            if status == "accepted":
                lot_id = e["id"]
                paid, debit, deposit = charge, e["principal"], e["rent"]
                position = dict(asset=asset, units=e["units"], basis=debit + paid,
                                buy_id=lot_id, at=at)
                reserves[lot_id] = deposit
                status = "bought"
        elif kind == "refund":
            status = refund_decision(reserves, e["buy_id"], e["amount"], lot_id)
            lot_id = e["buy_id"]
            if status == "accepted":
                returned = e["amount"]
                reserves[lot_id] -= returned
                status = "refunded"
        elif kind == "failed":
            status = failed_decision(e["side"], asset, position and position["asset"], charge, cash)
            if status == "charged":
                paid = charge
                net -= paid
                failed += 1
        elif position is None:
            status = "absent"
        elif asset != position["asset"]:
            status = "mismatch"
        elif at <= position["at"]:
            status = "time"
        elif kind == "missing" or not e["minimum"]:
            status = "missing"
        elif e["units"] > position["units"]:
            status = "oversell"
        elif charge > cash:
            status = "funds"
        else:
            left, basis, credit, result = allocate(position["units"], position["basis"],
                                                   e["units"], e["minimum"], charge)
            gross, paid = e["minimum"], charge
            net += result
            if left:
                position.update(units=left, basis=basis)
                status = "partial"
            else:
                position = None
                closed += 1
                status = "sold"

        if status not in ("bought", "sold", "partial", "refunded", "charged"):
            held += 1
            # A missed exit or unknown debit cannot be filled in by a later price.
            if frozen is None and (status == "unknown" or kind in ("sell", "missing")):
                frozen = e["id"]
        cash += gross + returned - debit - deposit - paid
        bought += debit
        proceeds += gross
        refunded += returned
        fees += paid
        reserved = sum(reserves.values())
        reconcile(cash, reserved, position["basis"] if position else 0, net, bought, proceeds, fees)
        rows.append(dict(id=e["id"], at=at, kind=kind, buy_id=lot_id, status=status,
                         event=deepcopy(e), before=before, principal=debit, fee=paid,
                         rent=deposit, refund=returned, proceeds=gross, cash=cash,
                         cash_change=cash-before, net_change=net-prior_net, net=net,
                         reserved=reserved, open=deepcopy(position)))
    reserved = sum(reserves.values())
    return dict(start=START, cash=cash, reserved=reserved, reserves=reserves, open=position,
                bought=bought, proceeds=proceeds, net=net, fees=fees, refunded=refunded,
                closed=closed, failed=failed, held=held, frozen=frozen, rows=rows,
                complete=bool(closed and not (position or reserved or held)))
