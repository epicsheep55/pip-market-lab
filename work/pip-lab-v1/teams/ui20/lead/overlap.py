"""Reproduce the shared-exposure warning from local public schedules. Python 3.12."""
from __future__ import annotations
import csv
import hashlib
import io
import json
from datetime import UTC, datetime
from itertools import combinations
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
DIGESTS = {}


def checked(name, release, *key):
    raw = (LAB / name).read_bytes()
    expected = json.loads((LAB / release).read_bytes())
    for part in key:
        expected = expected[part]
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected:
        raise ValueError(f"{name} no longer matches {release}")
    DIGESTS[name] = digest
    if name.endswith(".csv"):
        return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    return json.loads(raw)


def seconds(date):
    value = datetime.fromisoformat(date)
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return int(value.timestamp())


def stamp(t):
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%MZ")


class Lot(NamedTuple):
    symbol: str
    start: int
    end: int


def schedules():
    vibe = checked("teams/vibe_cross/Trades.csv", "teams/vibe_cross/Release.json",
                   "files", "Trades.csv")
    breezy = checked("teams/breezy_check/Sales.csv", "teams/breezy_check/Receipt.json",
                     "sha256", "Sales.csv")
    jev = checked("jev_replay/Recorded.json", "jev_replay/Match.json", "sources", "Recorded.json")
    periods = checked("jev_replay/Results.json", "jev_replay/Match.json", "sources", "Results.json")["periods"]
    scheduled = checked("jev_replay/Calendar.json", "jev_replay/Match.json", "sources", "Calendar.json")["periods"]
    sma = [Lot("BTC", seconds(t["entry_date"]) + 86400, seconds(t["exit_date"]))
           for t in vibe if t["case"] == "standard" and t["rule"] == "sma"]
    trend = [Lot(t["symbol"], int(t["entry"]), int(t["sale"]))
             for t in breezy if t["case"] == "standard" and t["window"] == "full"]
    intraday = []
    for book, result, selections in zip(jev, periods, scheduled, strict=True):
        filled = book["standard"]
        choices = selections["schedule"]
        account = result["accounts"]["standard"]
        assert len(filled) == account["summary"]["sales"] < len(choices) == 456
        assert filled[-1]["after"] == account["summary"]["last_cash"]
        assert stamp(choices[len(filled)]["t"])[:10] == account["blocked_on"]
        for t, decision in zip(filled, choices[:len(filled)], strict=True):
            assert (t["symbol"], t["t"]) == (decision["s"], decision["t"])
            assert t["after"] == t["before"] + t["net"]
            intraday.append(Lot(t["symbol"], t["t"] + 300, t["t"] + 1200))
    assert (len(sma), len(trend), len(intraday)) == (12, 83, 396)
    assert periods[0]["accounts"]["standard"]["end_cash"] is None
    assert periods[1]["accounts"]["standard"]["end_cash"] == 6255108
    series = {"cross": sma, "breezy": trend, "jev": intraday}
    for rows in series.values():
        assert all(t.start < t.end for t in rows)
        assert all(a.end <= b.start for a, b in zip(rows, rows[1:]))
    return series


def check_hourly():
    rows = checked("teams/beebots/beebots-30-days-hourly.csv", "teams/beebots/Sources.json",
                   "csv", "sha256")
    marks = [seconds(t["hour_utc"]) for t in rows]
    assert all(a < b and (b-a) % 3600 == 0 for a, b in zip(marks, marks[1:]))
    gaps = [dict(start=stamp(a), end=stamp(b), elapsed_hours=(b-a)//3600,
                 missing=(b-a)//3600 - 1)
            for a, b in zip(marks, marks[1:]) if b-a > 3600]
    assert (len(rows), [g["missing"] for g in gaps]) == (632, [14, 75])
    assert (marks[-1]-marks[0])//3600+1 == len(rows)+sum(g["missing"] for g in gaps)
    return {"position_overlap": None, "reason": "Hourly account totals lack positions.",
            "marks": len(rows), "gaps": gaps}


def intersect(schedules, names):
    # Advancing the earliest end cannot lose any future intersection.
    groups = [schedules[k] for k in names]
    ids = [0]*len(groups)
    spans = []
    while all(i < len(g) for i, g in zip(ids, groups)):
        lots = [g[i] for i, g in zip(ids, groups)]
        start, end = max(t.start for t in lots), min(t.end for t in lots)
        if start < end and len({t.symbol for t in lots}) == 1:
            spans.append((start, end, lots[0].symbol, tuple(ids)))
        for n, t in enumerate(lots):
            ids[n] += int(t.end == end)
    return spans


def verify_spans(schedules, names, spans):
    # Independent event sweep. End events sort before starts at equal timestamps.
    events = sorted((t, opening, k, ix, lot.symbol) for k in names
                    for ix, lot in enumerate(schedules[k])
                    for t, opening in ((lot.start, True), (lot.end, False)))
    active, expected = {}, []
    for t, opening, k, ix, symbol in events:
        if not opening:
            del active[k]
            continue
        assert k not in active
        active[k] = (ix, symbol)
        if len(active) == len(names) and {v[1] for v in active.values()} == {symbol}:
            end = min(schedules[key][v[0]].end for key, v in active.items())
            expected.append((t, end, symbol, tuple(active[key][0] for key in names)))
    assert not active and spans == expected


def summarize(series, names):
    spans = intersect(series, names)
    verify_spans(series, names, spans)
    counts = {k:len({r[3][i] for r in spans}) for i, k in enumerate(names)}
    symbols = {s:sum(r[2] == s for r in spans) for s in sorted({r[2] for r in spans})}
    return {"distinct_holds_with_overlap": counts, "intersections": len(spans),
            "by_symbol": symbols, "shared_seconds": sum(b-a for a,b,_,_ in spans),
            "first": {"start":stamp(spans[0][0]),"end":stamp(spans[0][1]),
                      "symbol":spans[0][2]} if spans else None}


def main():
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    fixture = {"a":[Lot("BTC",0,10), Lot("ETH",10,13), Lot("BTC",13,19)],
               "b":[Lot("BTC",10,15), Lot("BTC",15,20)]}
    expected = [(13,15,"BTC",(2,0)),(15,19,"BTC",(2,1))]
    assert intersect(fixture, list(fixture)) == expected
    verify_spans(fixture, list(fixture), expected)
    series = schedules()
    groups = [*combinations(series, 2), tuple(series)]
    result = {"scope":"Standard, completed positions. Both crossover boundary days excluded. UTC.",
              "positions_by_schedule":{k:len(v) for k, v in series.items()},
              "intersections":{" & ".join(k):summarize(series,k) for k in groups},
              "beebots":check_hourly(), "sha256_of_inputs":DIGESTS,
              "sha256_of_plan":hashlib.sha256((HERE/"Plan.md").read_bytes()).hexdigest(),
              "sha256_of_reader":hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    target = HERE / "Overlap.json"
    encoded = (json.dumps(result, indent=2)+"\n").encode("utf-8")
    if target.exists():
        if target.read_bytes() != encoded:
            raise ValueError("Retain the first result. Review changes under a new run.")
    else:
        target.write_bytes(encoded)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
