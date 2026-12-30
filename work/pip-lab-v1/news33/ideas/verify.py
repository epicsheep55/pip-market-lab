"""Replay archived metadata and synthetic failures without field requests or writes."""
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE/name).read_bytes())


def rerun(module,func,expected):
    data = run_path(str(HERE/module))[func]()
    assert data==read(expected),expected
    return data


def verify():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
            and sys.flags.no_site and sys.flags.dont_write_bytecode):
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
    a=rerun("archive.py","run","Coverage.json")
    b=rerun("residual/check.py","check","residual/Coverage.json")
    c=rerun("critic/check.py","check","critic/Check.json")
    assert a["forms"]==b["form_counts"]
    assert a["events"]==b["primary"]["issuer_period"]==a["missing_outcomes"]==4032
    assert a["issuers"]==b["primary"]["issuers"]==4016
    assert a["calendar"]["last"]==b["calendar"]["end"]
    assert a["optimistic_calendar"]["possible_entries"]==b["filing_day_only"]["entry"]==63
    assert a["optimistic_calendar"]["enough_for_exit"]==b["filing_day_only"]["full_span"]==35
    assert a["bulk_seen_utc"]==b["first_receipt_utc"]
    linked={s:v["filing_dates"][0] for s,v in a["current_mapping_only"].items() if v["filing_dates"]}
    assert linked==b["diagnostic_filed_dates"] and len(linked)==6
    assert a["measured"]==b["scored"]==b["known_at_time"]["entry"]==0
    assert a["average_excess"] is a["average_net"] is a["positive_share"] is None
    assert c["results"]["synthetic"] and len(c["sealed"]["changes_rejected"])==8
    assert c["sealed"]["aggregates"]["passes"]["passed"]
    print("PASS",a["events"],"missing of",a["events"],"originals, 0 scored,",
          c["results"]["count"],"synthetic cases, 8 rejected roster/calendar rewrites")


if __name__=="__main__":
    verify()
