"""Break one decision-to-entry interval into disjoint adjacent price differences."""
from datetime import datetime, timedelta
from decimal import Decimal as D
from itertools import product


HOUR = timedelta(hours=1)
STARTS = {"full": datetime(2025, 8, 1), "restart": datetime(2026, 8, 1)}
END = datetime(2026, 12, 1)
MOVES = ("delay", "first_gap", "within", "last_gap")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def hour(text):
    t = datetime.fromisoformat(text).replace(tzinfo=None)
    require(t.minute == 0 and text == t.isoformat(timespec="minutes") + "Z", "bad UTC hour")
    return t


def positive(value):
    x = D(value)
    require(x.is_finite() and x > 0, "missing or nonpositive price or quantity")
    return x


def sign(x):
    return int(x > 0) - int(x < 0)


def differences(key, row):
    window, feed, micro = key
    require((row["window"], row["signal"], row["execution"], row["mode"], row["micro"])
            == (window, feed, feed, "daily", micro), "mixed cohorts")
    decision, entry = hour(row["decision"]), hour(row["entry"])
    require(STARTS[window] <= decision and not decision.hour % 6 and entry + 24 * HOUR < END
            and entry - decision == HOUR, "not a one-hour interval")
    units = positive(row["units"])
    _, c1, o0, c0, o1 = (positive(row[f]) for f in ("c2", "c1", "o0", "c0", "o1"))
    require(set(row["marks"]) == {1, 4, 12, 24}, "missing or extra holding marks")
    for h, mark in row["marks"].items():
        require(mark["feed"] == feed and mark["micro"] == micro and mark["horizon"] == str(h)
                and all(mark[k] == row[k] for k in ("entry", "decision", "symbol"))
                and positive(mark["units"]) == units, "wrong holding cohort")
        require((positive(mark["raw_exit"]) - o1) * units == D(mark["gross"]),
                "entry opening does not reconcile to holding mark")
    first, inside, last = units * (o0 - c1), units * (c0 - o0), units * (o1 - c0)
    delay = units * (o1 - c1)
    require(delay == first + inside + last, "delay components do not telescope")
    return delay, first, inside, last


def summary(parts):
    totals = {name: sum((p[i] for p in parts), D(0)) for i, name in enumerate(MOVES)}
    boundary = totals["first_gap"] + totals["last_gap"]
    require(totals["within"] + boundary == totals["delay"], "double-counted boundary")
    first = sum(a != 0 for _, a, _, _ in parts)
    last = sum(b != 0 for _, _, _, b in parts)
    both = sum(a != 0 and b != 0 for _, a, _, b in parts)
    return dict(n=len(parts), elapsed_hours=len(parts), hours_per_decision=1,
                **{k: str(v) for k, v in totals.items()}, boundary_total=str(boundary),
                first_jumps=first, last_jumps=last, jumps=first + last,
                any_jump=first + last - both, both_jumps=both,
                sign_changes=sum(sign(d) != sign(w) for d, _, w, _ in parts),
                strict_reversals=sum(d * w < 0 for d, _, w, _ in parts),
                sign_changed=sign(totals["delay"]) != sign(totals["within"]))


def compare(key, rows):
    seen = set()
    groups = {"all": [], "zec": [], "other": []}
    for row in rows:
        require(row["decision"] not in seen, "duplicate decision")
        seen.add(row["decision"])
        moves = differences(key, row)
        groups["all"].append(moves)
        groups["zec" if row["symbol"] == "ZEC" else "other"].append(moves)
    result = {name: summary(parts) for name, parts in groups.items()}
    for k in (*MOVES, "n", "jumps", "any_jump", "sign_changes"):
        require(D(result["all"][k]) == D(result["zec"][k]) + D(result["other"][k]),
                "inconsistent subgroups")
    return result


def analyze(cases):
    require(set(cases) == set(product(STARTS, ("kucoin", "binance"), ("0", "200"))),
            "incomplete or unknown cases")
    result = {}
    try:
        for key, rows in cases.items():
            # PIP-352 Freeze.json fixes each window's funded cohort before this diagnostic.
            expected = 35 if key[0] == "restart" else 202 + int(key == ("full", "kucoin", "0"))
            require(len(rows) == expected, "incomplete funded cohort")
            result["|".join(key)] = compare(key, rows)
    except (TypeError, KeyError, ArithmeticError, AttributeError) as exc:
        raise ValueError("missing or malformed interval") from exc
    return result
