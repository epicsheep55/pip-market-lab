from decimal import Decimal
import json
from module import analyze


def scenario(rows, window="restart"):
    key = (window, "kucoin", "continuation", "0")
    feeds = ({}, {})
    for date, left, right in rows:
        t = f"2026-{date}T18:00Z"
        for target, net in zip(feeds, (left, right)):
            if net is not None:
                target[t] = dict(decision=t, symbol="ETH", entry=t.replace("18:", "19:"),
                                 exit="2026-11-30T19:00Z", net=net)
    result = analyze({key: feeds})
    json.dumps(result, allow_nan=False)
    return result["|".join(key)]


mixed = scenario([("09-01", "-.25", "-.10"), ("08-31", ".30", ".10"),
                  ("09-02", None, "-5"), ("08-15", "-8", None)])
assert mixed["paired"] == 2 and Decimal(mixed["net"]) == Decimal("-.15")
assert Decimal(mixed["drawdown"]) == Decimal(".25") and mixed["negative_months"] == 1
assert mixed["worst_months"] == ["2026-09"] and mixed["empty_months"] == ["2026-10", "2026-11"]

tie = scenario([("08-01", "1", "1"), ("08-02", "0", "1"),
                ("09-01", "-1", "0"), ("09-02", "0", "0")])
assert tie["peak_decision"] == "2026-08-02T18:00Z" and tie["peak_ties"] == 1
assert tie["trough_decision"] == "2026-09-01T18:00Z" and tie["trough_ties"] == 1

loss = scenario([("08-01", "-1", "0"), ("09-01", "0", "-1")])
assert loss["peak_decision"] == "start" and loss["worst_months"] == ["2026-08", "2026-09"]
assert loss["drawdown"] == "2"

later = scenario([("08-01", "-1", "0"), ("09-01", "3", "4")])
assert later["drawdown"] == "1" and later["peak_decision"] == "start"

flat = scenario([("08-01", "0", ".2")])
assert len(flat["empty_months"]) == 3 and flat["peak_decision"] is None
assert flat["trough_decision"] is None and flat["drawdown"] == "0"

empty = scenario([], "full")
assert empty["months"] == len(empty["empty_months"]) == len(empty["worst_months"]) == 16
assert empty["paired"] == 0 and empty["net"] == "0"
print("6 synthetic cases passed")
