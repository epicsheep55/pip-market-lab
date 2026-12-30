"""Independent synthetic checks for chronological stop propagation. No system access."""
from itertools import product
from collections import Counter

SKIP = {"absent", "no scanner", "interrupted", "prior stop"}
BAD = {"refused", "invalid"}
GOOD = {"ok", "late", "clock lag"}


def accepted(history, blocked=False):
    for status, stop, observed in history:
        if status in SKIP:
            if stop is not None or observed:
                return False
            if (status == "prior stop" and not blocked) or (status=="no scanner" and blocked):
                return False
            blocked |= status == "interrupted"
            continue
        if blocked or status not in BAD|GOOD:
            return False
        if stop is not (status in BAD) or observed is not (status=="ok"):
            return False
        blocked |= stop
    return True


def run():
    symbols = {s: (s, None if s in SKIP else s in BAD, s == "ok") for s in SKIP|BAD|GOOD}
    stats = Counter()
    for labels in product(sorted(symbols), repeat=4):
        first = next((i for i,s in enumerate(labels) if s in BAD|{"interrupted"}), 4)
        expected = "prior stop" not in labels[:first+1] and all(
            s in ("absent","prior stop","interrupted") for s in labels[first+1:])
        assert accepted([symbols[s] for s in labels]) == expected
        stats["accepted" if expected else "invalid"] += 1
    ok = symbols["ok"]
    assert not accepted([("refused",False,False),ok])
    assert not accepted([("invalid",False,False),ok])
    assert not accepted([symbols["refused"],ok])
    assert not accepted([symbols["interrupted"],ok])
    assert not accepted([("other",False,False)])
    assert not accepted([("ok",0,True)])
    assert not accepted([ok],blocked=True)
    assert accepted([symbols["prior stop"]],blocked=True)
    return dict(stats, explicit=8)


if __name__=="__main__":
    print(run())
