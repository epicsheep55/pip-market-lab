"""Allocate one synthetic lot's cash flows to their actual UTC months."""
from calendar import monthrange
from datetime import datetime


def _utc(value):
    if not isinstance(value, str) or len(value) != 20 or not value.endswith("Z"):
        raise ValueError("Expected UTC at whole-second precision")
    stamp = datetime.fromisoformat(value)
    if stamp.isoformat() != value[:-1] + "+00:00":
        raise ValueError("Expected YYYY-MM-DDTHH:MM:SSZ")
    return stamp


def _calendar(first, last):
    """Yield every touched month. Both boundary seconds count for coverage."""
    cursor = first.replace(day=1, hour=0, minute=0, second=0)
    while True:
        end = cursor.replace(day=monthrange(cursor.year, cursor.month)[1],
                             hour=23, minute=59, second=59)
        yield cursor.date().isoformat()[:7], first <= cursor and end <= last
        if last <= end:
            return
        if cursor.month == 12:
            cursor = cursor.replace(year=cursor.year + 1, month=1)
        else:
            cursor = cursor.replace(month=cursor.month + 1)


def report(events, start, as_of):
    """Reconcile one $8 record in integer millionths. A refund is a cash
    receipt on its own date. It never changes the earlier sale proceeds.
    """
    first, last = _utc(start), _utc(as_of)
    if first > last:
        raise ValueError("Observation ends before its start")
    months = {m: dict(month=m, full=full, opening_cash=0, purchases=0,
                      sale_proceeds=0, refunds=0, closing_cash=0, closing_refundable=0)
              for m, full in _calendar(first, last)}
    cash, reserved, setup = 8_000_000, 0, 0
    previous = first
    for index, event in enumerate(events):
        if not isinstance(event, dict) or event.keys() != {"at", "sequence", "kind", "amount", "cash", "reserved"}:
            raise ValueError("Expected a normalized funding event")
        if any(type(event[k]) is not int or event[k] < 0 for k in ("sequence", "amount", "cash", "reserved")):
            raise ValueError("Sequence and money must be nonnegative integers")
        instant = _utc(event["at"])
        if not previous <= instant <= last or event["sequence"] != index:
            raise ValueError("Event outside observation or out of order")
        kind = "buy" if index == 0 else "sell" if index == 1 else "refund"
        if event["kind"] != kind:
            raise ValueError("Expected a single purchase, sale and any refunds in order")
        amount = event["amount"]
        month = months[event["at"][:7]]
        if kind == "buy":
            if not amount or event["reserved"] > amount:
                raise ValueError("Invalid purchase or refundable deposit")
            cash -= amount
            reserved = setup = event["reserved"]
            month["purchases"] += amount
        elif kind == "sell":
            if instant == previous:
                raise ValueError("Sale must follow purchase")
            cash += amount
            month["sale_proceeds"] += amount
        else:
            if not 0 < amount <= reserved:
                raise ValueError("Invalid refund amount")
            cash += amount
            reserved -= amount
            month["refunds"] += amount
        if (cash, reserved) != (event["cash"], event["reserved"]):
            raise ValueError("Event balances do not reconcile")
        previous = instant

    opening, carry = 8_000_000, 0
    for row in months.values():
        row["opening_cash"] = opening
        opening += row["sale_proceeds"] + row["refunds"] - row["purchases"]
        row["closing_cash"] = opening
        if row["purchases"]:
            carry += setup
        carry -= row["refunds"]
        row["closing_refundable"] = carry
    if (opening, carry) != (cash, reserved):
        raise ValueError("Monthly balances do not reconcile")
    return list(months.values())
