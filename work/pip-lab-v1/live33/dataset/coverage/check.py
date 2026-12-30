"""PIP-468. Frozen nomination demand before occupancy, size or stop filters."""

import csv
import hashlib
import io
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

SOURCE = "relay128/ideas/breadth/Schedule.csv"
SHA = "f194086a83480e943a079bb411b6e233962528cc6c8618a206c40de0d74fa53c"
SIGNALS = ("kucoin", "binance")
HOUR = 3600
STARTS = {w: int(datetime(y, 8, 1, tzinfo=timezone.utc).timestamp())
          for w, y in (("full", 2025), ("restart", 2026))}
END = int(datetime(2026, 12, 1, tzinfo=timezone.utc).timestamp())
EXPECTED = {("kucoin", "full"): (1948, 640, 4, 355, 281),
            ("binance", "full"): (1948, 635, 3, 342, 290),
            ("kucoin", "restart"): (488, 150, 4, 81, 65),
            ("binance", "restart"): (488, 147, 3, 75, 69)}


def require(test, message):
    if not test:
        raise ValueError(message)


def expand():
    with (Path(__file__).resolve().parents[3] / SOURCE).open("rb") as f:
        raw = f.read(121342)
    require(hashlib.sha256(raw).hexdigest() == SHA, "changed PIP-440 schedule")
    rows = csv.reader(io.StringIO(raw.decode("ascii")), strict=True)
    require(next(rows) == ["feed", "decision", "symbol", "rising", "hours"], "schema")
    grids = {k: {} for k in EXPECTED}
    totals = {k: Counter() for k in EXPECTED}
    for signal, decision, symbol, rising, hours in rows:
        d = int(datetime.fromisoformat(decision).timestamp())
        require(signal in SIGNALS and decision.endswith("Z"), "signal or timezone")
        require(hours == (("72" if rising == "7" else "24") if symbol else ""),
                "inconsistent preselected holding period")
        for window, start in STARTS.items():
            if d < start:
                continue
            key = (signal, window)
            counter, grid = totals[key], grids[key]
            require(d == start + 6 * HOUR * counter["reviews"] and d < END, "calendar")
            counter["reviews"] += 1
            if not symbol:
                counter["blank"] += 1
                continue
            counter["named"] += 1
            entry = d + HOUR
            expiry = entry + int(hours) * HOUR
            if expiry >= END:
                counter["late"] += 1
                continue
            counter["eligible_" + hours] += 1
            grid.setdefault((symbol, d - HOUR), set()).add("close")
            # Request complete open, low and close through the expiry hour.
            for second in range(entry, expiry + HOUR, HOUR):
                grid.setdefault((symbol, second), set()).update(("open", "low", "close"))
    for key, counter in totals.items():
        actual = tuple(counter[t] for t in ("reviews", "named", "late", "eligible_24", "eligible_72"))
        require(actual == EXPECTED[key], "calendar or late counts differ")
        counter["eligible"] = counter["named"] - counter["late"]
    return grids, totals


def demand():
    """Map (signal, window) to {(ticker, UTC Unix second): fields} on either execution feed."""
    return expand()[0]


def summary(g):
    counts = Counter(field for fields in g.values() for field in fields)
    return {"hours": len(g), "fields": counts.total(), "by_field": dict(sorted(counts.items()))}


def overlap(a, b):
    shared = a.keys() & b.keys()
    common = {k: a[k] & b[k] for k in shared}
    both = summary(common)
    return {"shared_hours": len(shared), "shared_fields": both["fields"],
            "shared_by_field": both["by_field"],
            "shared_hours_without_shared_field": sum(not v for v in common.values()),
            "union_hours": len(a) + len(b) - len(shared),
            "union_fields": sum(map(len, a.values())) + sum(map(len, b.values())) - both["fields"]}


def check():
    grids, totals = expand()
    cases = {}
    for (signal, window), g in grids.items():
        counts = totals[signal, window]
        stats = summary(g)
        require(stats["by_field"]["close"] == len(g), "close count")
        stats["prior_close_only_hours"] = len(g) - stats["by_field"]["open"]
        stats["prior_close_inside_other_span"] = counts["eligible"] - stats["prior_close_only_hours"]
        require(stats["by_field"]["open"] == stats["by_field"]["low"], "open/low count")
        require(all(t % HOUR == 0 and STARTS[window] - HOUR <= t < END for _, t in g), "bounds")
        cases[signal + "|" + window] = {**counts, **stats}
    restarts = {}
    for signal in SIGNALS:
        full, restart = grids[signal, "full"], grids[signal, "restart"]
        require(all(fields <= full.get(k, set()) for k, fields in restart.items()),
                "restart introduces unseen field demand")
        restarts[signal] = overlap(full, restart)
    return {"source": SOURCE, "sha256": SHA, "end_exclusive_utc": "2026-12-01T00:00Z",
            "cases": cases, "full_restart_overlap": restarts,
            "signal_overlap": {w: overlap(grids["kucoin", w], grids["binance", w])
                               for w in STARTS}}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
