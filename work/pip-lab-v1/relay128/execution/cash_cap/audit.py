"""PIP-437. Bind a synthetic 500000-unit buy to the independently fixed plan.

Disproof is a retained pair after changing just the plan, just one buy
representation, or the representations together to a different size or unit.
One-unit changes in both directions distinguish equality from a tolerance.
"""

from copy import deepcopy
import json

PLANNED = 500_000
NEIGHBORS = (PLANNED - 1, PLANNED + 1)
ALL = frozenset({"review", "candidate", "request", "echo", "hop", "receipt", "leg"})


def _wire(body):
    return json.dumps(body, separators=(",", ":"), allow_nan=False).encode("ascii")


def _amount(packet, fields, amount):
    trace, receipt = packet["trace"], packet["receipt"]
    event = trace["events"][0]
    body = json.loads(event["body"])
    assert _wire(body) == event["body"]
    locations = {
        "review": (packet["review"], "principal", int),
        "candidate": (trace["candidates"][0], "principal", int),
        "request": (event, "raw", int),
        "echo": (body, "inAmount", str),
        "hop": (body["routePlan"][0]["swapInfo"], "inAmount", str),
        "receipt": (receipt, "principal", int),
        "leg": (receipt["buy"], "input_raw", str),
    }
    assert locations.keys() == ALL and fields <= ALL
    for key, (target, attr, kind) in locations.items():
        assert type(target[attr]) is kind and target[attr] == kind(PLANNED)
        if key in fields:
            target[attr] = kind(amount)
    event["body"] = _wire(body)


def _currency(packet, label, change):
    for key in ("review", "receipt"):
        assert packet[key]["quote"] == "USDC"
        if key in change:
            packet[key]["quote"] = label
    if "trace" in change:
        # A distinct invented source on the buy and destination on the sale.
        alternate = "1" * 31 + "Q"
        buy, sale = packet["trace"]["events"][:2]
        assert buy["src"] == sale["dst"] != alternate
        for event, side, index, field in (
            (buy, "src", 0, "inputMint"), (sale, "dst", -1, "outputMint")
        ):
            body = json.loads(event["body"])
            hop = body["routePlan"][index]["swapInfo"]
            assert event[side] == body[field] == hop[field]
            event[side] = body[field] = hop[field] = alternate
            event["body"] = _wire(body)


def check(fixture, inspect):
    counts = dict(controls=0, single_field=0, single_stale=0,
                  coherent_neighbor=0, cross_size=0, currency=0)

    def test(packet, group):
        original = deepcopy(packet)
        result = inspect(packet)
        assert packet == original, group
        expected = group == "controls"
        assert result["matched"] is expected, (group, counts[group])
        assert type(result["reasons"]) is list and bool(result["reasons"]) != expected
        assert all(result[k] is False for k in ("trusted", "live_authority", "admissible"))
        for key in ("official_credit", "verified_trades", "calls", "delay_ms"):
            assert type(result[key]) is int and result[key] == 0
        counts[group] += 1

    for n in (1, 2, 3):
        packet = fixture(n)
        _amount(packet, set(), PLANNED)
        test(packet, "controls")
    for value in NEIGHBORS:
        for field in sorted(ALL):
            for subset, group in (({field}, "single_field"), (ALL - {field}, "single_stale")):
                packet = fixture()
                _amount(packet, subset, value)
                test(packet, group)
        packet = fixture()
        _amount(packet, ALL, value)
        test(packet, "coherent_neighbor")
    for value in (420_000, 750_000, 820_000):
        for subset in (ALL - {"review", "candidate"}, ALL - {"review"}, ALL):
            packet = fixture()
            _amount(packet, subset, value)
            test(packet, "cross_size")
    for label in ("USDT", "SOL"):
        for subset in ({"review"}, {"receipt"}, {"review", "receipt"}):
            packet = fixture()
            _currency(packet, label, subset)
            test(packet, "currency")
    for subset in ({"trace"}, {"trace", "receipt"}, {"trace", "review", "receipt"}):
        packet = fixture()
        _currency(packet, "TEST", subset)
        test(packet, "currency")
    assert tuple(counts.values()) == (3, 14, 14, 2, 9, 9)
    return counts
