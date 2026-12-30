"""Map validated paper events to explicit fee and refundable deposit amounts."""


def _money(value):
    if type(value) is not int or value < 0:
        raise ValueError("expected a nonnegative integer in micro-USDC")
    return value


def _fees(event):
    if type(event) is not dict:
        raise ValueError("expected a ledger event")
    fees = event.get("fees")
    if type(fees) is not dict or set(fees) != {"network", "priority", "setup", "other"}:
        raise ValueError("expected four explicit fee components")
    return {key: _money(value) for key, value in fees.items()}


def amounts(buy, sale):
    """The caller checks event identities, chronology, quantities and proceeds."""
    fees = _fees(buy)
    proof = {
        "entry_fee": fees["network"] + fees["priority"] + fees["other"],
        "setup": fees["setup"],
        "refundable_setup": _money(buy.get("rent")),
    }
    if sale is not None:
        proof["exit_fee"] = sum(_fees(sale).values())
    return proof


def check():
    """Move one micro-USDC from expense to deposit at unchanged cash outlay."""
    buy = dict(id="b", at=1, kind="buy", asset="A", units=3, principal=500000,
               fees=dict(network=2, priority=3, setup=2, other=5), rent=11)
    shifted = dict(buy, fees=dict(buy["fees"], setup=1), rent=12)
    sale = dict(id="s", at=2, kind="sell", asset="A", units=3, minimum=500040,
                fees=dict(network=1, priority=2, setup=4, other=8))
    before, after = amounts(buy, sale), amounts(shifted, sale)
    proofs = (before, after)
    expense = [p["entry_fee"] + p["setup"] + p["exit_fee"] for p in proofs]
    reserve = [p["refundable_setup"] for p in proofs]
    gain = [sale["minimum"] - buy["principal"] - cost for cost in expense]
    # Independent cash calculation uses the original event fields.
    cash = [8000000 - b["principal"] - sum(b["fees"].values()) - b["rent"]
            + sale["minimum"] - sum(sale["fees"].values()) for b in (buy, shifted)]
    recovered = [cash[i] + reserve[i] for i in range(2)]
    checks = {
        "open purchase omits exit": amounts(buy, None) == {
            "entry_fee": 10, "setup": 2, "refundable_setup": 11},
        "sale includes all four charges": before["exit_fee"] == after["exit_fee"] == 15,
        "expense falls by one": expense == [27, 26],
        "deposit rises by one": reserve == [11, 12],
        "same spendable cash before refund": cash == [8000002, 8000002],
        "economic gain rises by one": gain == [13, 14],
        "late refund adds no gain": all(
            recovered[i] - 8000000 == gain[i] for i in range(2)),
    }
    for label, passed in checks.items():
        if not passed:
            raise AssertionError(label)
    return len(checks)


if __name__ == "__main__":
    print(check(), "split checks passed")
