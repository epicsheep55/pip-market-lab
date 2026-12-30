"""Read only the preregistered PIP-426 settlements. Print exact JSON, never new prices."""
from bisect import bisect_right
import csv
from datetime import datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[3] / "progress50/ideas/round59"
START = {"full":"2025-08-01T00:00Z", "restart":"2026-08-01T00:00Z"}
parse = datetime.fromisoformat
END = parse("2026-12-01T00:00Z")
H = timedelta(hours=72)
BASE = D(8)


def stamp(t):
    return t.strftime("%Y-%m-%dT%H:%MZ")


def read(name, pin):
    source = SOURCE / name
    assert sha256(source.read_bytes()).hexdigest() == pin
    with source.open(newline="", encoding="utf8") as stream:
        return list(csv.DictReader(stream))


def key(row):
    return row["window"], row["feed"], row["micro"]


def measure(a, rows):
    start = parse(START[a["window"]])
    assert len(rows) == int(a["sales"])
    assert not a["problem"] and not any(D(a[k]) for k in ("missing","unresolved","outstanding_debit"))
    entries, exits, debits = [], [], []
    levels = [BASE]
    for row in rows:
        e, x = map(parse,(row["entry"],row["exit"]))
        assert start <= e < x < END and (not exits or exits[-1] < e)
        assert x-e <= H and (row["reason"] == "stop" or x-e == H)
        debit = D(row["debit"])
        assert 0 < debit <= min(levels[-1], D(row["cap"]))
        change = D(row["credit"]) - debit
        assert change == D(row["net"]) and levels[-1]+change == D(row["settled"])
        entries.append(e)
        exits.append(x)
        debits.append(debit)
        levels.append(levels[-1]+change)
    assert levels[-1] == D(a["cash"]) == D(a["remaining_cash"])
    assert levels[-1]-BASE == D(a["gross"])-D(a["cost"])

    def state(t):
        n = bisect_right(exits,t)
        debit = debits[n] if n < len(entries) and entries[n] <= t else D(0)
        return {"time":stamp(t), "settlements":n, "realized_balance":levels[n],
                "open_debit":debit, "free_cash":levels[n]-debit}

    # R(t+H)-R(t) can change only when either boundary crosses a sale.
    # Include purchase timestamps too for exact open debit at either end.
    points = {start, END-H}
    points.update(t for event in entries+exits for t in (event,event-H) if start <= t <= END-H)

    def span(t):
        left, right = state(t), state(t+H)
        lo, hi = left["settlements"], right["settlements"]
        return {"start":left, "end":right, "sales":hi-lo,
                "enclosed":sum(t <= entries[i] for i in range(lo,hi)),
                "symbols":[s["symbol"] for s in rows[lo:hi]],
                "net":levels[hi]-levels[lo]}

    cases = [span(t) for t in sorted(points)]
    best = max(cases, key=lambda v:v["net"])
    peak = max(levels)
    return {"days":(END-start).days, "sales":len(rows), "first":cases[0], "best":best,
            "most_sales":max(cases,key=lambda v:v["sales"]),
            "max_fully_enclosed":max(c["enclosed"] for c in cases),
            "peak":peak, "peak_at":stamp(([start]+exits)[levels.index(peak)]),
            "close":levels[-1], "gained_3_in_72h":best["net"] >= 3,
            "reached_11":peak >= 11}


def calculate():
    if not __debug__:
        raise RuntimeError("Assertions required")
    assert sha256((HERE/"Plan.md").read_bytes()).hexdigest() == "4dc126ecdecdab615b4a9e5163c373cef9c7f21611de94b0ad870875bfed5334"
    accounts = read("Accounts.csv","b7fdef82dd4f5fae0d9d08c4c98c3e5af2f09daadea77a166509b78408210a74")
    sales = read("Sales.csv","09368bb6daf5d03ebb0f779c7e8d3ee480077dc820f68fd3faca53bb04d3c19f")
    expected = set(product(START, ("kucoin","binance"), ("0","200")))
    assert len(accounts) == len(expected) and set(map(key,accounts)) == set(map(key,sales)) == expected
    return {"|".join(key(a)):measure(a,[s for s in sales if key(s)==key(a)]) for a in accounts}


if __name__ == "__main__":
    print(json.dumps(calculate(), default=str, indent=2))
