"""PIP-468. Trace the potential hours of frozen crossed appointments, without pricing."""

import csv
import hashlib
import io
import json
import runpy
from collections import Counter
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
USES = "1c42ec4c15b377aba137272331f8eeb6f7de096e7cf709cdd5227f4e922908de"
SCHEDULE = "f194086a83480e943a079bb411b6e233962528cc6c8618a206c40de0d74fa53c"
OPPOSITE = {"binance": "kucoin", "kucoin": "binance"}
H = 3600
END = int(datetime.fromisoformat("2026-12-01T00:00Z").timestamp())
STARTS = {"full": "2025-08-01T00:00Z", "restart": "2026-08-01T00:00Z"}


def require(ok, error):
    if not ok:
        raise ValueError(error)


def metadata(path, digest, columns):
    with (ROOT / path).open("rb") as f:
        raw = f.read(150000)
    require(hashlib.sha256(raw).hexdigest() == digest, "changed " + path)
    data = csv.reader(io.StringIO(raw.decode("ascii")), strict=True)
    header = next(data)
    indices = [header.index(name) for name in columns.split()]
    for row in data:
        yield tuple(row[i] for i in indices)


def check():
    prior = runpy.run_path(str(HERE / "check.py"))["demand"]()
    schedule = {(src, time): (ticker, hours) for src, time, ticker, hours in
                metadata("relay128/ideas/breadth/Schedule.csv", SCHEDULE,
                         "feed decision symbol hours") if ticker}
    columns = "window signal execution micro decision symbol hours origin"
    uses = metadata("live33/ideas/Uses.csv", USES, columns)
    by_source = Counter()
    accounts, new = set(), set()
    all_hours = {venue: set() for venue in OPPOSITE}
    new_hours = {venue: set() for venue in OPPOSITE}
    original_hours = {venue: set() for venue in OPPOSITE}
    for window, src, venue, cost, time, ticker, hours, origin in uses:
        require(src in OPPOSITE and venue == OPPOSITE[src], "cross direction")
        require(window in STARTS and time >= STARTS[window], "before start")
        require(cost in ("0", "200"), "unknown cost setting")
        require(schedule.get((src, time)) == (ticker, hours), "nomination or duration")
        d, duration = int(datetime.fromisoformat(time).timestamp()), int(hours)
        require(d + (duration + 1) * H < END, "late appointment")
        identity = (venue, cost, time, ticker, duration)
        require((window, identity) not in accounts, "repeated fee-window appointment")
        accounts.add((window, identity))
        by_source[origin] += 1
        # The prior close and every potential holding hour including ordinary
        # expiry. No assumption about reaching a particular hour or field.
        keys = {(ticker, d + j * H) for j in (-1, *range(1, duration + 2))}
        require(keys <= prior[src, window].keys(), "outside source/window demand")
        all_hours[venue].update(keys)
        if origin == "cross_new":
            require(identity not in new and window == "full", "unexpected new use")
            new.add(identity)
            new_hours[venue].update(keys)
        elif origin == "cross_repeated":
            require(identity in new and window == "restart", "unmatched repeat metadata")
        else:
            require(origin == "original", "unrecognized provenance")
            original_hours[venue].update(keys)
    require(by_source == {"original": 1088, "cross_new": 372, "cross_repeated": 144}, "use counts")
    executions = {}
    for venue, src in OPPOSITE.items():
        missing = new_hours[venue]
        crossed = prior[src, "full"].keys()
        diagonal = prior[venue, "full"].keys()
        universal = crossed | diagonal
        require(missing <= crossed and all_hours[venue] <= universal, "unexpected hour")
        require(missing | original_hours[venue] == all_hours[venue], "unexplained appointment keys")
        ids = [k for k in new if k[0] == venue]
        executions[venue] = {
            "signal": src, "cross_new_rows": len(ids),
            "cross_new_distinct_without_fee": len({k[2:] for k in ids}),
            "cross_new_keys": len(missing), "matched_crossed": len(missing & crossed),
            "outside_crossed": len(missing - crossed), "crossed_demand": len(crossed),
            "also_diagonal": len(missing & diagonal), "outside_diagonal": len(missing - diagonal),
            "full_demand_union": len(universal), "outside_union": len(missing - universal),
            "original_keys": len(original_hours[venue]),
            "overlap_with_original": len(missing & original_hours[venue]),
            "all_uses_union": len(all_hours[venue]),
        }
    sums = {name: sum(d[name] for d in executions.values()) for name in
            ("cross_new_rows", "cross_new_distinct_without_fee", "cross_new_keys",
             "matched_crossed", "outside_crossed", "crossed_demand", "also_diagonal",
             "outside_diagonal", "full_demand_union", "outside_union", "all_uses_union")}
    return {"uses_sha256": USES, "appointment_rows": len(accounts), "origins": dict(by_source),
            "by_execution": executions, "feed_qualified_totals": sums}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
