"""Frozen calendar and PIP-246 comparators only. Never score the new rule."""
from collections import defaultdict
from csv import DictReader
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import json
import runpy

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
PINS = "d0a3edea498f47f38735e4119bfadafefcba05ac06823a6293518454c2f2be34"
NAMES = ("COST", "GOOGL", "JNJ", "JPM", "KO", "NVDA", "WMT", "XOM")
CAL = "teams/stock_daily/calendar_check/"
OLD = "teams/stock_selection/"


def check():
    if not __debug__:
        raise RuntimeError("Requires assertions")
    data = (HERE / "Inputs.json").read_bytes()
    assert sha256(data).hexdigest() == PINS
    pins = json.loads(data)
    for name, pin in pins.items():
        assert sha256((LAB / name).read_bytes()).hexdigest() == pin, name
    read = lambda path: json.loads((LAB / path).read_bytes())
    source = read("multi_asset/Source.json")
    assert source["daily_sha256"] == pins["multi_asset/Adjusted.csv"]
    assert source["plan"] == pins["multi_asset/Source.md"]
    receipt = read(OLD + "results/Evidence.json")
    assert receipt["seal"] == pins[OLD + "Seal.json"]
    for name in ("Plan.md", "study.py"):
        assert read(OLD+"Seal.json")["files"][name] == pins[OLD+name]
    for name in ("Accounts", "Weights", "Months"):
        assert receipt["files"][name] == pins[OLD+"results/"+name+".csv"]
    cal = read(CAL+"Calendar.json")
    assert cal["files"]["sessions.py"] == pins[CAL+"sessions.py"]
    sessions = runpy.run_path(str(LAB / CAL / "sessions.py"))["sessions"]
    full = sessions(date.fromisoformat(cal["start"]), date.fromisoformat(cal["end"]))
    assert sha256("".join(f"{d}\n" for d in full).encode()).hexdigest() == cal["session_yyyy_mm_dd_lf_sha256"]

    # Check the labels and exact session sequence without decoding numeric fields.
    with (LAB / "multi_asset/Adjusted.csv").open("rb") as f:
        header = f.readline().decode("ascii").strip().split(",")
        assert header == ["Date"] + source["symbols"] and len(set(header)) == 25
        assert {"SPY", *NAMES}.issubset(header)
        days = []
        for row in f:
            assert row[10:11] == b","
            days.append(date.fromisoformat(row[:10].decode("ascii")))
    assert len(days) == source["sessions"] == 2902
    assert tuple(days) == sessions(date(2014,12,31),date(2026,7,17))
    spans = defaultdict(list)
    for d in days:
        spans[d.isoformat()[:7]].append(d)
    api = runpy.run_path(str(HERE/"controls.py"))
    month = api["month"]
    assert list(spans) == [month(i) for i in range(-13,127)]
    windows = []
    for i in range(126):
        baseline = spans[month(i-13)][-1]
        prior = [d for j in range(i-12,i-1) for d in spans[month(j)]]
        last, trade = spans[month(i-1)], spans[month(i)]
        assert baseline < prior[0] < prior[-1] < last[0] < last[-1] < trade[0] < trade[3]
        assert [baseline]+prior+last == list(sessions(baseline,last[-1]))
        windows.append(dict(baseline=str(baseline),first_change=str(prior[0]),
                            prior_end=str(prior[-1]),recent_start=str(last[0]),
                            known_through=str(last[-1]),first=str(trade[0]),fourth=str(trade[3])))
    active = [d for i in range(126) for d in spans[month(i)]]
    assert (str(active[0]), str(active[-1]),len(active)) == (receipt["first"],receipt["last"],receipt["daily_sessions"])

    # Inspect published target weights. Do not recompute trades or consult candidate results.
    targets = {"cash": {}, "spy":{"SPY":Decimal(1)},
               "equal":{"SPY":Decimal("0.8"), **dict.fromkeys(NAMES, Decimal("0.025"))}}
    seen = set()
    with (LAB / OLD / "results/Weights.csv").open(encoding="ascii") as f:
        for row in DictReader(f):
            name = row["key"]
            if name not in targets:
                continue
            key = (name,row["month"])
            assert key not in seen
            seen.add(key)
            assert {s:Decimal(row[s]) for s in header[1:] if Decimal(row[s])} == targets[name]
            assert Decimal(row["cash"]) == 1-sum(targets[name].values())
    assert seen == {(s,month(i)) for s in targets for i in range(126)}
    accounts = api["controls"]()
    filed = read("news33/ideas/residual/Coverage.json")["known_at_time"]
    assert filed["missing_outcome"] == filed["events"] == 4032
    totals = {s:{c:accounts[(s,c,"retain","2016-01",126)]["cash"]
                 for c in ("lower","standard","stress")} for s in targets}
    return dict(input_files=len(pins), names=list(NAMES), sessions=len(days), active=len(active),
                windows=len(windows), first=windows[0], last=windows[-1], target_rows=len(seen),
                prior_control_rows=len(accounts), prior_full_retained=totals,
                missing_filings_outcomes=filed["missing_outcome"])


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
