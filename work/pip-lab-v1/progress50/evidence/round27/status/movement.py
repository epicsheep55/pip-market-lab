"""Reconcile one synthetic purchase, its sale and separately dated deposit returns."""
from datetime import datetime


def _amount(value):
    if type(value) is not int or value < 0:
        raise ValueError("expected a nonnegative integer in millionths of a dollar")
    return value


def _time(value):
    if type(value) is not str or len(value) != 20 or not value.endswith("Z"):
        raise ValueError("expected a UTC timestamp")
    instant = datetime.fromisoformat(value)
    if instant.isoformat(timespec="seconds").replace("+00:00", "Z") != value:
        raise ValueError("expected exact UTC seconds")
    return value


def reconcile(row, deposit, refunds):
    """Read one funded row. Its 'after' balance excludes every refund, even at sale."""
    if type(row) is not dict or not {"entry", "exit", "status", "before", "after_entry", "after"} <= row.keys():
        raise ValueError("expected one complete funded record")
    if type(refunds) is not list:
        raise ValueError("expected chronological refund records")
    entry = _time(row["entry"])
    before = _amount(row["before"])
    unspent = _amount(row["after_entry"])
    after = _amount(row["after"])
    debit = before - unspent
    reserved = _amount(deposit)
    if debit <= 0 or reserved > debit:
        raise ValueError("a deposit must be covered by the paid debit")
    events = [dict(at=entry, sequence=0, kind="buy", amount=debit,
                   cash=unspent, reserved=reserved)]
    if row["status"] == "open":
        if row["exit"] is not None or after != unspent or refunds:
            raise ValueError("a missing sale keeps the entire debit open")
        return dict(cash=unspent, reserved=reserved, returned=0,
                    outstanding=debit, events=events)
    if row["status"] != "closed":
        raise ValueError("expected a funded open or closed purchase")

    prior = _time(row["exit"])
    if prior < entry or after < unspent:
        raise ValueError("invalid sale time or negative proceeds")
    cash = after
    events.append(dict(at=prior, sequence=1, kind="sell", amount=after - unspent,
                       cash=cash, reserved=reserved))
    for sequence, refund in enumerate(refunds, 2):
        if type(refund) is not dict or type(refund.get("sequence")) is not int or refund["sequence"] != sequence:
            raise ValueError("refunds must follow the sale in source order")
        at = _time(refund.get("at"))
        if at < prior:
            raise ValueError("refund precedes the sale or an earlier refund")
        amount = _amount(refund.get("amount"))
        if not 0 < amount <= reserved:
            raise ValueError("refund must be positive and within the remaining deposit")
        reserved -= amount
        cash += amount
        events.append(dict(at=at, sequence=sequence, kind="refund", amount=amount,
                           cash=cash, reserved=reserved))
        prior = at
    return dict(cash=cash, reserved=reserved, returned=deposit - reserved,
                outstanding=0, events=events)
