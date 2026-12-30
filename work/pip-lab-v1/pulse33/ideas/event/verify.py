"""Read-only metadata checks, no new data collection or observed quote calculations."""
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE/name).read_bytes())


def run(name,fn="check"):
    return run_path(str(HERE/name))[fn]()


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
    r=run("coverage.py","coverage")
    assert r==read("Coverage.json") and r["orders"]==0
    b=run("residual/check.py")
    assert b==read("residual/Coverage.json")
    dates=run("residual/dates.py")
    assert dates["last_unadjusted_common"]<b["first_seen"][:10]
    p=r["primary"]
    assert p["documents"]==b["events"]==24 and p["distinct_urls"]==18
    assert p["announcement_count"]==b["announcements"]==14
    assert p["with_us_listing"]==b["us_events"]==b["missing_event_windows"]==12
    assert p["us_listing_references"]==b["us_references"]==b["missing_listing_windows"]==13
    assert p["explicit_us_timestamps"]==b["known_publication_seconds"]==4
    assert p["currently_common"]==b["common"]==11
    assert r["verified_windows"]==b["admissible"]==0 and b["issuers"]==8
    assert r["stock_net"] is r["benchmark_net"] is r["excess"] is None
    assert r["feed_metadata_only"]["publication_within_archive"]==b["feed_in_period"]==7
    assert r["feed_metadata_only"]["published"]==b["feed_missing_post_receipt"]==57
    critical=run("critic/check.py")
    assert critical==read("critic/Check.json")
    assert critical["results"]["synthetic"] and critical["results"]["count"]==68
    assert len(critical["followup"])==11
    print("PASS 12 verified announcements, 13 US references, 0 priced windows, 68+11 synthetic cases")


if __name__=="__main__":
    verify()
