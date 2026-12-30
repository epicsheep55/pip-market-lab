"""Reproduce the fixed stock filter and independent critic offline, without writes."""
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE/name).read_bytes())


def verify():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.dont_write_bytecode
            and sys.flags.isolated and sys.flags.no_site):
        raise RuntimeError("Use Python 3.12 -B -I -S")
    pins=read("Release.json")["files"]
    for name,pin in pins.items():
        assert sha256((HERE/name).read_bytes()).hexdigest()==pin,name
    owners=read("Owners.json")
    assert [e["id"] for e in owners]==["ideas","residual","critic"]
    assert all(e["task"] and e["file"] in pins for e in owners)
    for page in HERE.rglob("*.md"):
        for link in re.findall(r"\]\(([^)]+)\)",page.read_text(encoding="utf8")):
            if not link.startswith("https://"):
                assert (page.parent/link.split("#")[0]).exists(),(page,link)
    inputs=run_path(str(HERE/"residual/check.py"))["check"]()
    assert inputs["prior_control_rows"]==363 and inputs["target_rows"]==378
    assert inputs["windows"]==126 and inputs["active"]==2637
    assert inputs["missing_filings_outcomes"]==4032
    lead=run_path(str(HERE/"trial.py"))
    assert lead["probes"]()
    result=lead["compute"]()
    other=run_path(str(HERE/"critic/check.py"))["check"]()
    assert other==read("critic/Check.json")
    code=run_path(str(HERE/"summary.py"))
    agreement=code["reconcile"](result,other)
    report=code["summary"](result,agreement)
    assert report==read("Summary.json")
    assert not report["passes"] and not report["growth_goal"] and not report["closure_goal"]
    assert report["most_important_direct"]=="NVDA"
    assert sum(report["per_company"].values())==report["held_in_cash"]
    assert all(float(item["change"])<0 for item in report["omission"])
    print("PASS",agreement["monthly_decisions"],"decisions,",agreement["account_paths"],
          "paths,",agreement["detailed_months"],"months. Standard gap to equal USD",
          report["change_vs_controls"]["full_5"]["equal"])


if __name__=="__main__":
    verify()
