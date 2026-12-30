"""Reconcile the independent reviewers before any chart rendering. Python 3.12."""
import csv
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

TEAM = Path(__file__).resolve().parents[1]
hashes = {}


def raw(rel):
    data = (TEAM / rel).read_bytes()
    hashes[rel] = hashlib.sha256(data).hexdigest()
    return data


def doc(rel):
    return json.loads(raw(rel))


def micro(dollars):
    if not dollars:
        return None
    value = Decimal(dollars) * 1_000_000
    assert value == int(value)
    return int(value)


def reconcile():
    assert __debug__ and sys.version_info[:2] == (3, 12)
    truth = doc("result_math/Truth.json")
    table = list(csv.DictReader(raw("result_math/Series.csv").decode().splitlines()))
    assert len(table) == 6556 and truth["series_sha256"] == hashes["result_math/Series.csv"]
    recount = doc("chart_gaps/Recount.json")
    raw("chart_gaps/audit.py")
    assert recount["audit_sha256"] == hashes["chart_gaps/audit.py"]
    points = json.loads(subprocess.check_output(
        [sys.executable, "-B", "-I", "-S", str(TEAM / "chart_gaps/audit.py"), "--points"]))
    cases = doc("copy_critic/Counterexamples.json")["cases"]
    assert set(cases) == {"V1","V2","J1","J2","J3","B1","B2","H1","H2"}

    def series(study, period, scenario):
        return [(r["utc"], micro(r["closed_balance_usd"]), micro(r["mark_usd"]), r["point"])
                for r in table if (r["study"],r["period"],r["scenario"]) == (study,period,scenario)]

    counts = {}
    for key, rows in points.items():
        if key.startswith("vibe/"):
            _, year, scenario = key.split("/")
            expected = [(date, cash, equity, "daily_close") for date,equity,cash in rows]
            assert expected == series("BTC",year,scenario)
            counts[key] = len(rows)
    assert sum(counts.values()) == 4260
    v1 = cases["V1"]
    assert [v1["day"], micro(v1["liquidation_mark"]), micro(v1["last_settled"])] in points["vibe/2024/sma_standard"]
    for v2 in cases["V2"]:
        case = truth["BTC"][str(v2["year"])]["sma_standard"]
        assert case["sales"] == v2["sales"] and case["without_best"] == micro(v2["net_less_best"])

    trend = series("Breezy","full","standard")
    assert trend[0] == ("2024-08-01T00:00Z",8_000_000,None,"start")
    assert trend[1:] == [(time,cash,None,"sale") for time,cash,_ in points["breezy/full"]]
    counts["breezy/full"] = len(trend)-1
    assert counts["breezy/full"] == cases["B2"]["distinct_sales"]
    assert micro(cases["B1"]["first_BTC_held"]) == recount["breezy"]["held_first_terminal_only"]

    for half in ("early","late"):
        standard = series("Jev",half,"standard")
        gross = series("Jev",half,"gross")
        other = points["jev/"+half]
        assert standard[:-1] == [(time,cash,None,"sale_by_decision_clock") for time,cash,_ in other]
        assert gross[:len(other)] == [(time,cash,None,"sale_by_decision_clock") for time,_,cash in other]
        report = recount["jev"][half]
        assert standard[-1] == (report["stop_at"],report["final"],None,
                                "unknown_price" if half == "early" else "size_limit")
        counts["jev/"+half] = len(other)
    assert cases["J1"]["final"] is None and micro(cases["J1"]["last_settled"]) == points["jev/early"][-1][1]

    runs = points["beebots/runs"]
    first = datetime.fromisoformat(runs[0][0][1])
    expected = {h:(t,None,mark,"observed") for group in runs for h,t,mark in group}
    bee = series("BeeBots","30 days","hourly")
    assert len(bee) == 721 and len(expected) == 632
    for h,row in enumerate(bee):
        t = (first+timedelta(hours=h)).strftime("%Y-%m-%dT%H:%MZ")
        assert row[0] == t and row == expected.get(h,(t,None,None,"missing"))
    counts["beebots/observed"] = len(expected)
    assert sum(counts.values()) == 5371

    independent = doc("chart_gaps/Overlap.json")
    ours = doc("lead/Overlap.json")["intersections"]
    both = ours["cross & breezy & jev"]
    assert independent["positive_pair_intersections"] == ours["cross & breezy"]["intersections"]
    assert sum(r["both"] for r in independent["halves"].values()) == both["intersections"] == 8
    assert sum(r["shared_minutes"] for r in independent["halves"].values())*60 == both["shared_seconds"]
    faults = doc("accessibility/Isolated01.json")
    assert len(faults["rows"]) == 9 and all(r["detected"] for r in faults["rows"])
    for item in doc("lead/Fixture-2.json")["runs"]:
        assert not item["problems"] and len(set(item["visits"][1:])) == 12
        assert {"cross-breezy missing text 1","breezy-jev active","jev-cross source",
                "beebots-cross changed chart"} <= set(item["negativeControl"])

    return {"stage":"Historical inputs and synthetic fixtures only",
            "series_points":counts, "common_points":sum(counts.values()),
            "additional_same_sale_gross_jev_values":counts["jev/early"]+counts["jev/late"],
            "missing_beebots_slots":len(bee)-len(expected),"jev_stops":2,
            "btc_triple_overlaps":both["intersections"], "sha256":hashes,
            "reader":hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("Assertions must be enabled")
    data = reconcile()
    output = (json.dumps(data,indent=2)+"\n").encode("utf-8")
    destination = TEAM / "lead/Reconciled.json"
    if destination.exists():
        assert destination.read_bytes() == output, "Retain the first run and review changes separately"
    else:
        with destination.open("xb") as file:
            file.write(output)
    print(data["common_points"],"matched source points,",data["missing_beebots_slots"],"missing BeeBots hours.")
