"""PIP-468. Derive crossed dependencies from the frozen decision timeline only.

No evaluation, repricing, cache replay or field interception. Every set contains
distinct dependencies, so a second request for the same field does not add a key.
"""

import csv
import hashlib
import io
import json
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
PINS = {
    "live33/ideas/Uses.csv": "1c42ec4c15b377aba137272331f8eeb6f7de096e7cf709cdd5227f4e922908de",
    "live33/ideas/Reviews.csv": "6a9d530ef185f7e793a5007279d0b2a74f4611bd6ac4d1be9db1640b11ccbfe0",
    "live33/ideas/Sales.csv": "8dfc16e99398660b1169ae42c9a47f1a8448a5fefff9f717b1ae3c96370c66b9",
    "relay128/ideas/breadth/Schedule.csv": "f194086a83480e943a079bb411b6e233962528cc6c8618a206c40de0d74fa53c",
    "relay128/ideas/retest/primary.py": "6558f6aaa125f8687b1e0f1004196800539ec3b18b3649280e2887bae44a95b8",
    "progress50/robustness/round61/extension/Delta.csv":
        "b08f467bd44bd75a0ccd986052cdbe4cf871bb6dcc6989763e24d9e44cc03171",
}
KEY = "window signal execution micro decision"
H = timedelta(hours=1)
END = datetime.fromisoformat("2026-12-01T00:00Z")
GROUPS = ("different_hold", "different_ticker", "blank_execution", "same_ticker_same_hold")


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def content(path):
    with (ROOT / path).open("rb") as f:
        raw = f.read(600000)
    require(hashlib.sha256(raw).hexdigest() == PINS[path], path)
    return raw


def table(path, names):
    rows = csv.reader(io.StringIO(content(path).decode("ascii")), strict=True)
    header = next(rows)
    positions = [header.index(n) for n in names.split()]
    for row in rows:
        yield tuple(row[p] for p in positions)


def index(path, names):
    out = {}
    for row in table("live33/ideas/" + path + ".csv", KEY + " " + names):
        require(row[:5] not in out, "duplicate " + path)
        out[row[:5]] = row[5:]
    return out


def stamp(t):
    return t.isoformat(timespec="minutes").replace("+00:00", "Z")


def reconstruct():
    content("relay128/ideas/retest/primary.py")  # bind the published branch semantics
    schedule = {(feed, d): (s, h) for feed, d, s, h in
                table("relay128/ideas/breadth/Schedule.csv", "feed decision symbol hours")}
    uses = index("Uses", "symbol hours status origin")
    reviews = index("Reviews", "symbol hours status")
    sales = index("Sales", "symbol hours entry exit reason")
    require(len(schedule) == 3896 and len(reviews) == 9744, "source count")
    require(set(sales) == {k for k, r in reviews.items() if r[2] == "bought"}, "booked mismatch")
    require(set(uses) == {k for k, r in reviews.items() if r[2] in ("close", "open", "bought")},
            "review/appointment disagreement")
    required, potential, groups, stages = {}, {}, {}, {}
    for k, (symbol, hours, status, origin) in uses.items():
        if origin != "cross_new":
            continue
        window, sig, venue, fee, decision = k
        require(window == "full" and {sig, venue} == {"kucoin", "binance"}
                and fee in ("0", "200"), "unexpected case")
        require(schedule[sig, decision] == (symbol, hours), "changed appointment")
        require(reviews[k] == (symbol, hours, "bought" if status == "ok" else status), "status")
        other, hold = schedule[venue, decision]
        groups[k] = ("blank_execution" if not other else "different_ticker" if symbol != other
                     else "different_hold" if hours != hold else "same_ticker_same_hold")
        d = datetime.fromisoformat(decision)
        entry, expiry = d + H, d + (1 + int(hours)) * H
        require(expiry < END and hours in ("24", "72"), "time cutoff")
        prior = (venue, symbol, stamp(d - H))
        path = [(venue, symbol, stamp(entry + i * H)) for i in range(int(hours) + 1)]
        potential[k] = {prior, *path}
        required[k] = {(*prior, "close")}
        stages[k] = status
        if status == "close":
            continue
        required[k].add((*path[0], "open"))
        if status == "open":
            continue
        require(status == "ok" and k in sales, "unexplained status")
        sym, h, bought, sold, why = sales[k]
        require((sym, h, bought) == (symbol, hours, stamp(entry)), "booking metadata")
        n = (datetime.fromisoformat(sold) - entry) // H
        require(0 <= n < len(path) and path[n][2] == sold, "off-grid exit")
        require(why == ("time" if n == int(hours) else "stop"), "exit reason")
        stages[k] = why
        # Every completed, surviving hour checks its low and validates a close.
        # The exit hour never marks a close. Only a stop checks its low.
        required[k].update((*key, field) for key in path[:n] for field in ("low", "close"))
        required[k].add((*path[n], "open"))
        if why == "stop":
            required[k].add((*path[n], "low"))
    require(len(required) == 372, "new appointments")
    return required, potential, groups, stages


def fields():
    """Per crossed miss, return distinct (execution, ticker, UTC label, field)."""
    return reconstruct()[0]


def digest(rows):
    return hashlib.sha256("".join(",".join(row) + "\n" for row in sorted(rows)).encode()).hexdigest()


def check():
    need, potential, groups, stages = reconstruct()
    delta = set(table("progress50/robustness/round61/extension/Delta.csv", "feed symbol hour"))
    booked = {k for k in need if stages[k] in ("time", "stop")}
    hits = {k for k, values in need.items() if any(f[:3] in delta for f in values)}

    def summary(appointments):
        spans = set().union(*(potential[k] for k in appointments))
        used = set().union(*(need[k] for k in appointments))
        keys = {f[:3] for f in used}
        extra = {f for f in used if f[:3] in delta}
        require(keys <= spans, "outside scheduled span")
        return {"appointments": len(appointments), "booked": len(booked & appointments),
                "stages": dict(sorted(Counter(stages[k] for k in appointments).items())),
                "potential_keys": len(spans), "potential_delta_keys": len(spans & delta),
                "required_keys": len(keys), "required_fields": len(used),
                "delta_appointments": len(hits & appointments),
                "delta_booked": len(booked & hits & appointments),
                "delta_keys": len(keys & delta), "delta_fields": len(extra),
                "delta_by_field": dict(sorted(Counter(f[-1] for f in extra).items()))}

    totals = summary(set(need))
    require(totals["potential_keys"] == 7340 and totals["booked"] == 164, "crossed baseline")
    combined = set().union(*need.values())
    report = {"all": totals, "booked": summary(booked), "unbooked": summary(set(need) - booked),
              "required_sha256": digest(combined),
              "delta_fields_sha256": digest(f for f in combined if f[:3] in delta),
              "by_nomination": {}, "by_execution": {}, "by_stage": {}}
    for group in GROUPS:
        members = {k for k in need if groups[k] == group}
        report["by_nomination"][group] = {"all": summary(members), "booked": summary(members & booked)}
    for venue in ("binance", "kucoin"):
        report["by_execution"][venue] = summary({k for k in need if k[2] == venue})
    for stage in ("close", "open", "time", "stop"):
        report["by_stage"][stage] = summary({k for k in need if stages[k] == stage})
    return report


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
