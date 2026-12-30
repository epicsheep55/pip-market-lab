"""Independent integer arithmetic for a single closed synthetic purchase.

No receipt creation, authentication, rule validation or trade simulation.
"""


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _number(record, key):
    amount = record.get(key)
    _require(type(amount) is int and amount >= 0, "Invalid or missing " + key)
    return amount


def _charges(event):
    fees = event.get("fees")
    names = {"network", "priority", "setup", "other"}
    _require(type(fees) is dict and fees.keys() == names, "Incomplete fee breakdown")
    return {name: _number(fees, name) for name in names}


def verify(packet, row, items):
    """Return True for consistent, fully settled arithmetic. Reject discrepancies."""
    _require(type(packet) is dict and packet.get("synthetic") is True
             and packet.get("role") in ("timed", "stop"), "Expected synthetic packet")
    _require(type(row) is dict and row.get("status") == "closed", "Expected closed row")
    events = packet.get("events")
    _require(type(events) is list and len(events) in (2, 3)
             and all(type(e) is dict for e in events), "Expected one round trip")
    buy, sale = events[:2]
    _require(buy.get("kind") == "buy" and sale.get("kind") == "sell", "Invalid legs")
    asset = buy.get("asset")
    _require(type(asset) is str and asset and asset == sale.get("asset"), "Asset mismatch")
    units = _number(buy, "units")
    _require(units > 0 and units == _number(sale, "units"), "Full lot required")
    principal = _number(buy, "principal")
    _require(principal == 500_000, "Wrong principal")
    rent = _number(buy, "rent")
    entry, exit_costs = _charges(buy), _charges(sale)
    amounts = {
        "entry_fee": entry["network"] + entry["priority"] + entry["other"],
        "setup": entry["setup"],
        "refundable_setup": rent,
        "exit_fee": sum(exit_costs.values()),
    }
    _require(type(items) is dict and items.keys() == amounts.keys(), "Incorrect item coverage")
    for key, expected in amounts.items():
        item = items[key]
        _require(type(item) is dict and item.keys() == {"source", "amount"}
                 and _number(item, "amount") == expected, "Inconsistent " + key)

    release = 0
    if len(events) == 3:
        refund = events[2]
        buy_id = buy.get("id")
        _require(refund.get("kind") == "refund" and type(buy_id) is str and buy_id
                 and refund.get("buy_id") == buy_id, "Unlinked refund")
        _require(_number(refund, "at") == _number(sale, "at"), "Refund outside sale second")
        release = _number(refund, "amount")
        _require(release > 0, "Empty refund")
    _require(release == rent, "Rent not exactly settled")

    before = _number(row, "before")
    available = _number(row, "after_entry")
    final = _number(row, "after")
    _require(before == 8_000_000, "Wrong starting cash")
    debit = principal + sum(entry.values()) + rent
    _require(debit <= 620_000 and before - available == debit, "Inconsistent purchase")
    _require(amounts["exit_fee"] <= available, "Cannot prepay sale charges")
    minimum = _number(sale, "minimum")
    _require(final - available - release + amounts["exit_fee"] == minimum,
             "Inconsistent sale minimum or final cash")
    return True
