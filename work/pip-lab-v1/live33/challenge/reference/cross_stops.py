"""PIP-470. Hold the signal fixed and compare released original and crossed clocks.

No price files or scoring functions. A sale closes its position for decisions
strictly later than its exit. The exposure difference is (earlier, later].
"""

from collections import Counter
from datetime import datetime, timedelta, UTC
from hashlib import sha256
from itertools import product
from pathlib import Path
import csv
import io
import json


LAB = Path(__file__).resolve().parents[3]
FILES = {
    "schedule": ("relay128/ideas/breadth/Schedule.csv", "f194086a83480e943a079bb411b6e233962528cc6c8618a206c40de0d74fa53c"),
    "original_reviews": ("relay128/ideas/Reviews.csv", "5dd30e39bbde5016ac1f39d1f66bd89f7f40b93840be47cfeda3f4bb1ab17726"),
    "original_sales": ("relay128/ideas/Sales.csv", "ec03c53e758fe0e4b64aa0582836aef7e49e5b9f831968fe38f7ca7926bba40f"),
    "crossed_reviews": ("live33/ideas/Reviews.csv", "6a9d530ef185f7e793a5007279d0b2a74f4611bd6ac4d1be9db1640b11ccbfe0"),
    "crossed_sales": ("live33/ideas/Sales.csv", "8dfc16e99398660b1169ae42c9a47f1a8448a5fefff9f717b1ae3c96370c66b9"),
}
START = {"full": datetime(2025, 8, 1, tzinfo=UTC), "restart": datetime(2026, 8, 1, tzinfo=UTC)}
END = datetime(2026, 12, 1, tzinfo=UTC)
HOUR = timedelta(hours=1)
FEEDS = ("kucoin", "binance")


def require(ok, detail):
    if not ok:
        raise ValueError(f"PIP-470 clock comparison failed: {detail}")


def released(name):
    path, fingerprint = FILES[name]
    with (LAB / path).open("rb") as source:
        data = source.read(524288)
    require(len(data) < 524288 and sha256(data).hexdigest() == fingerprint, name)
    rows = {}
    for r in csv.DictReader(io.StringIO(data.decode("utf-8-sig"))):
        if name == "schedule":
            k = r["feed"], r["decision"]
        else:
            signal = r.get("feed", r.get("signal"))
            if name.startswith("crossed"):
                require({signal, r["execution"]} == set(FEEDS), "wrong execution feed")
            k = r["window"], signal, r["micro"], r["decision"]
        require(k not in rows, ("duplicate", k))
        rows[k] = r
    return rows


def verify():
    schedule = released("schedule")
    r0, r1 = released("original_reviews"), released("crossed_reviews")
    s0, s1 = released("original_sales"), released("crossed_sales")
    require(r0.keys() == r1.keys() and len(r0) == 9744 and len(schedule) == 3896, "calendar")
    require(s0.keys() == s1.keys() and len(s0) == 564, "changed purchase set")
    counts, hours = Counter(), Counter()
    pairs, changes = [], []
    for window, signal, micro in product(START, FEEDS, ("0", "200")):
        t = START[window]
        occupied_through = [t - HOUR, t - HOUR]
        pair = {"window": window, "signal": signal, "micro": micro,
                "first_different_status": None, "first_different_purchase": None,
                "reviews": 0, "purchases": 0, "exit_changes": 0, "different_occupancy_blank": 0}
        while t < END:
            stamp = t.strftime("%Y-%m-%dT%H:%MZ")
            k = window, signal, micro, stamp
            signal_row = schedule[signal, stamp]
            a, b = r0[k], r1[k]
            require(a["symbol"] == b["symbol"] == signal_row["symbol"]
                    and b["hours"] == signal_row["hours"], ("nomination", k))
            status = a["status"]
            if status != b["status"] and pair["first_different_status"] is None:
                pair["first_different_status"] = stamp
            if (status == "bought") != (b["status"] == "bought") and pair["first_different_purchase"] is None:
                pair["first_different_purchase"] = stamp
            require(status == b["status"], ("status difference", k, status, b["status"]))
            require((status == "bought") == (k in s0), ("purchase record", k))
            busy = [t <= exit_time for exit_time in occupied_through]
            if busy[0] != busy[1]:
                require(status == "blank", ("different occupancy with nominee", k))
                pair["different_occupancy_blank"] += 1
            if a["symbol"]:
                require(busy[0] == busy[1] == (status == "busy"), ("occupied mismatch", k))
            else:
                require(status == "blank", ("blank status", k))
            counts[status] += 1
            pair["reviews"] += 1
            if status == "bought":
                left, right = s0[k], s1[k]
                h = int(b["hours"])
                require(h in (24, 72) and right["hours"] == b["hours"], ("duration", k))
                hours[h] += 1
                pair["purchases"] += 1
                entry = t + HOUR
                for i, sale in enumerate((left, right)):
                    require(sale["symbol"] == a["symbol"] and datetime.fromisoformat(sale["entry"]) == entry, k)
                    exit_time = datetime.fromisoformat(sale["exit"])
                    expiry = entry + h * HOUR
                    require(expiry < END and ((sale["reason"] == "stop" and entry <= exit_time < expiry)
                            or (sale["reason"] == "time" and exit_time == expiry)), ("exit", k))
                    occupied_through[i] = exit_time
                if left["exit"] != right["exit"] or left["reason"] != right["reason"]:
                    pair["exit_changes"] += 1
                    earlier, later = sorted(occupied_through)
                    between = []
                    clock = t + 6 * HOUR
                    while clock <= later:
                        if earlier < clock:
                            date = clock.strftime("%Y-%m-%dT%H:%MZ")
                            require(schedule[signal, date]["symbol"] == "", ("nonblank interval", k, date))
                            between.append(date)
                        clock += 6 * HOUR
                    changes.append({"window": window, "signal": signal, "micro": micro, "decision": stamp,
                                    "symbol": a["symbol"], "hours": h, "blank_reviews": between,
                                    "release_gap_hours": (later - earlier) // HOUR,
                                    "executions": {feed: [sale["reason"], sale["exit"]]
                                                   for feed, sale in ((signal, left), (right["execution"], right))}})
            t += 6 * HOUR
        pairs.append(pair)
    require(counts == {"blank": 6600, "busy": 1512, "late": 28, "close": 1034, "open": 6, "bought": 564},
            "paired status census")
    require(hours == {24: 332, 72: 232}, "paired horizons")
    require(Counter((r["decision"], r["hours"], r["release_gap_hours"], len(r["blank_reviews"]))
                    for r in changes) == {("2025-10-08T18:00Z", 72, 22, 4): 4,
                                          ("2025-11-30T18:00Z", 24, 1, 0): 2}, "exit changes")
    require(all(r["window"] == "full" and r["symbol"] == "ZEC"
                and (r["hours"] == 72 or r["signal"] == "kucoin") for r in changes), "witnesses")
    require(sum(p["different_occupancy_blank"] for p in pairs) == 16, "occupied clock count")
    return {"pairs": pairs, "matched_statuses": dict(counts), "exit_changes": changes,
            "eligibility_changes": 0, "unique_changed_dates": 2, "fresh_sales": 0}


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
