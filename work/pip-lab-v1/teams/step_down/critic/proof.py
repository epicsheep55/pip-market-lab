"""PIP-100 independent artificial controls. No market or project code imports."""
from fractions import Fraction as Q
from hashlib import sha256
from math import ceil
from pathlib import Path
import json
import sys


# Integer account units of 10^-11 dollars. Quotes below are in whole micro-USDC.
S = 10**11
U = 100000
F = 50000 * 6129
D = 754475 * 6129
BIG, SMALL = 620000, 420000


def gross(p, bp, mark=100):
    return int(p * Q(10000 - bp, 10000)**2 * Q(mark, 100))


def gates(p, new, cash, rev):
    b = p * U + F + new * D
    return {name for name, ok in {
        "cap": b <= 8 * S // 10,
        "liquid": cash >= b,
        "ten": cash >= 10 * b,
        "reverse": rev * U - 2 * F >= p * U * Q(95, 100),
        "mark": min(p * U * Q(97, 100), rev * U) - F > b * Q(85, 100),
    }.items() if not ok}


def thresholds():
    table = []
    for p in BIG, SMALL:
        for new in (False, True):
            b = p * U + F + new * D
            req = ceil((p * U * Q(95, 100) + 2 * F) / U)
            stop = int((b * Q(85, 100) + F) / U)
            profit = (b + F) // U + 1
            row = dict(principal=p, fresh=new, debit_ticks=b, minimum_cash_ticks=10*b,
                       reverse_floor=req, highest_stop=stop, first_gain=profit)
            assert 97 * p * U > 85 * b + 100 * F
            assert not gates(p, new, 10*b, req)
            assert gates(p, new, 10*b-1, req) == {"ten"}
            assert gates(p, new, b-1, req) == {"ten", "liquid"}
            assert gates(p, new, 10*b, req-1) == {"reverse"}
            assert gates(p, new, 10*b-1, req-1) == {"ten", "reverse"}
            assert (stop * U - F) * 100 <= 85 * b < ((stop + 1) * U - F) * 100
            assert (profit-1) * U - F <= b < profit * U - F
            for bp in 50, 150:
                rev = gross(p, bp)
                assert not gates(p, new, 10*b, rev)
                row["gross_"+str(bp)] = rev
            table.append(row)
    return table


def choose(cash, owned, candidates, fallback=True):
    if not candidates:
        return None
    token = min(candidates)
    fresh = token not in owned
    failed = gates(BIG, fresh, cash, gross(BIG, 50))
    if not failed:
        return token, BIG
    if fallback and failed == {"ten"} and not gates(SMALL, fresh, cash, gross(SMALL, 50)):
        return token, SMALL
    return None


def trade(cash, owned, selected, mark=100):
    token, p = selected
    b = p * U + F + (token not in owned) * D
    return cash - b + gross(p, 50, mark) * U - F, owned | {token}


def scheduled(cash, owned, token, missing=None, stop=None, end=54):
    # Only a selected order at hour zero and a synthetic tape through its exit.
    if 49 >= end:
        return "late", cash, owned, None
    selected = choose(cash, owned, [token])
    if not selected or missing == 1:
        return "cancel", cash, owned, None
    p = selected[1]
    b = p * U + F + (token not in owned) * D
    after_buy = cash - b
    due, low = 49, None
    for t in range(1, 50):
        if t == missing:
            return "unpriced", after_buy, owned | {token}, None
        if t == due:
            out = after_buy + U * gross(p, 50, min(low or 100, 100)) - F
            return "stop" if low else "time", out, owned | {token}, t
        px = 80 if t == stop else 100
        if 100 * (gross(p, 50, px) * U - F) <= 85 * b:
            low, due = px, t + 1


def witness():
    # Artificial completed signals every 54 hours. Entry D+1, flat lows, sale D+49.
    cash, owned = 8*S, set()
    for n in range(1, 141):
        selected = choose(cash, owned, ["PYTH"])
        assert selected == ("PYTH", BIG)
        cash, owned = trade(cash, owned, selected)
        if n == 103:
            partial = cash
    assert partial == 668541622725 and cash == 622979822725
    assert choose(cash, owned, ["PYTH"], False) is None
    small = choose(cash, owned, ["PYTH"])
    assert small == ("PYTH", SMALL)
    flat = cash
    for _ in range(194):
        assert choose(flat, owned, ["PYTH"]) == small
        flat, _ = trade(flat, owned, small)
    assert flat == 422791222725 and choose(flat, owned, ["PYTH"]) is None
    recovery, _ = trade(cash, owned, small, 103)
    assert cash < 623064500000 <= recovery
    big = choose(recovery, owned, ["PYTH"])
    assert big == ("PYTH", BIG)
    after, _ = trade(recovery, owned, big)
    assert after < cash
    # Fresh JUP is first in priority. A prior PYTH destination already exists.
    prior = ["JUP", "PYTH"]
    selected = choose(partial, owned, prior)
    assert selected == ("JUP", SMALL)
    lost, both = trade(partial, owned, selected)
    assert 623064500000 <= lost < partial < 669306272750
    assert choose(lost, both, ["JUP"]) == ("JUP", BIG)
    assert choose(lost, both, ["PYTH"]) == ("PYTH", BIG)
    assert choose(partial, owned, ["PYTH"], False) == ("PYTH", BIG)
    assert choose(450000000000, owned, prior) is None
    assert choose(450000000000, owned, ["PYTH"]) == small
    # 95% low triggers only the new 42-cent purchase. A gap down sets the price.
    low = gross(SMALL, 50, 95)
    assert 362669 < low <= 401974
    gap, _ = trade(partial, owned, selected, min(95, 90))
    assert 100 * (partial - gap) > 15 * (SMALL*U + F + D)
    assert scheduled(partial, owned, "JUP", end=49)[0] == "late"
    assert scheduled(partial, owned, "JUP", missing=1) == ("cancel",partial,owned,None)
    assert scheduled(partial, owned, "JUP", missing=0) == ("time",lost,both,49)
    for lost_bar in 4, 6:
        assert scheduled(partial, owned, "JUP", missing=lost_bar, stop=5) == (
            "unpriced",partial - SMALL*U - F - D,both,None)
    # Carried-in positions preclude another choice at the actual exit open.
    for trigger, next_free in ((1,6), (5,12), (48,54)):
        label, _, _, exit_hour = scheduled(partial, owned, "JUP", stop=trigger)
        assert label == "stop" and exit_hour == trigger + 1
        assert min(d for d in range(6, 55, 6) if d > exit_hour) == next_free
    return dict(flat_140=cash, flat_334=flat, after_small_gain=recovery,
                after_following_large=after, flat_103=partial,
                after_new_small_loss=lost, gap_loss=partial-gap)


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and not sys.flags.optimize
    here = Path(__file__).resolve().parent
    docs = here.parents[1] / "solana_range"
    pins = {n:sha256((docs/n).read_bytes()).hexdigest() for n in ("Plan.md", "Schema.md")}
    assert pins == {"Plan.md":"f7ce0bea8876524a8f55f7a048ec6287b06144103b1143bbcbc694e0ccb0d5bc",
                    "Schema.md":"b0939e8eb76b5abc9f1aa44141020ce7b0071de45e1614534e90b4f6afc06431"}
    result = dict(inputs=pins, ticks_per_dollar=S, thresholds=thresholds(), examples_ticks=witness())
    raw = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode("ascii")
    path = here / "Proof.json"
    if not path.exists():
        with path.open("xb") as out:
            out.write(raw)
    assert path.read_bytes() == raw
    print(sha256(raw).hexdigest())
