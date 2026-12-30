"""Offline checks for observed inventory, synthetic challenges and an independent proxy."""
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE/name).read_bytes())


def run(name):
    return run_path(str(HERE/name))


def controls():
    checks = run("critic/check.py")["check"]()
    assert checks == read("critic/Check.json")
    assert checks["results"]["calls"] == 234
    assert checks["first_boundaries"]["bad_prior"]["ranked"] == 0
    assert checks["first_boundaries"]["bad_unit"]["ranked"] == 4
    assert checks["revised_boundaries"]["bad_prior"]["ranked"] == 3
    assert checks["revised_boundaries"]["bad_unit"]["ranked"] == 3
    panel = run("residual/check.py")["check"]()
    assert panel == read("residual/Results.json")
    assert run("lead_check.py")["check"](panel) == 2633
    witness = run("residual/counterexample.py")["check"]()
    assert witness["scope"]=="artificial"
    assert witness["comparisons"] == witness["larger_deviations"] == witness["reversals"] == 2
    assert witness["same_direction"] == 0
    return (checks["results"]["calls"], panel["pooled"]["eligible"])


def verify():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
            and sys.flags.no_site and sys.flags.dont_write_bytecode):
        raise RuntimeError("Use Python 3.12 -B -I -S")
    release = read("Release.json")
    for name,digest in release["files"].items():
        assert sha256((HERE/name).read_bytes()).hexdigest()==digest,name
    owners = read("Owners.json")
    assert [e["id"] for e in owners]==["ideas","residual","critic"]
    assert all(o["file"] in release["files"] and o["task"] for o in owners)
    for name in HERE.rglob("*.md"):
        for target in re.findall(r"\]\(([^)]+)\)",name.read_text(encoding="utf8")):
            if not target.startswith("https://"):
                assert (name.parent/target.split("#")[0]).exists(),(name,target)
    calls,dates = controls()
    observed = run("observed.py")["calculate"]()
    assert observed == read("Observed.json")
    assert observed["asof"]=="2026-12-30"
    summary = observed["summary"]
    bounds = run("critic/counts.py")["check"]()
    assert bounds == read("Coverage.json")
    for team, row in observed["sources"].items():
        b = bounds[team]
        assert b["status"]=="read" and row["rows_sha256"] == b["sha256"]
        assert row["rows"]==b["rows"] and row["price_present"]==b["positive_price"]
        assert row["stock_type_rows"]==b["eligible_type"]
        assert row["current_date_rows"]==b["target_asof"]
        assert row["other_dated_rows"]+row["current_date_rows"]==b["known_asof"]
        assert row["prior_present"]==b["positive_prior"]
    assert summary["comparable"]<=sum(b["visible_candidates"] for b in bounds.values())
    assert sum(r["rows"] for r in observed["by_venue_kind"])==summary["rows"]
    assert summary["ranked"]<=summary["comparable"]<=summary["priced"]<=summary["rows"]
    print("PASS",summary["rows"],"inventory rows,",summary["comparable"],"comparable,",
          summary["ranked"],"ranked,",calls,"synthetic calls,",dates,"separate archive checks")


if __name__=="__main__":
    verify()
