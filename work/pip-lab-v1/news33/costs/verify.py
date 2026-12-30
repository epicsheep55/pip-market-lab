"""Read-only checks of recorded evidence. No fetching or assumptions about missing releases."""
from datetime import datetime, date, timezone, timedelta
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent


def unique(items):
    assert len(dict(items)) == len(items)
    return dict(items)


def load(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"), object_pairs_hook=unique)


def digest(name):
    return sha256((HERE/name).read_bytes()).hexdigest()


def verify():
    assert digest("Events.json")=="35d2978d03594ebee204a28385743247dfbbc048ea169c488f91a766a829d9ec"
    rows = load("Events.json")
    assert rows==[load("US.json"), *load("reversal/Events.json")] and len(rows)==2
    count = run_path(str(HERE/"critic/check.py"))["check"](rows)
    assert count==70
    fed, boi = rows
    assert all(r["listings"]==[] and r["category"]=="macro" for r in rows)
    for row in rows:
        assert 0 <= (date(2026,12,30) - date.fromisoformat(row["published_date"])).days < 90
    notes=load("FederalReserve.json")["source_records"]
    receipts=[load(f["receipt"]) for f in notes]
    for r in receipts:
        assert r["http"]==200 and r["started_utc"]<=r["seen_utc"]
        assert r["url"].startswith("https://www.federalreserve.gov/")
        assert 0 < r["bytes"] <= 716800 and len(bytes.fromhex(r["sha256"]))==32
    calendar, release, january, operational, feed = [item["observations"] for item in notes]
    assert fed["url"]==receipts[1]["url"] and fed["seen_utc"]==receipts[1]["seen_utc"]
    assert fed["published_date"]==release["published_date"]==operational["published_date"]
    assert release["release_time_as_printed"]=="2:00 p.m. EST"
    native=datetime(2026,12,9,14,tzinfo=timezone(timedelta(hours=-5)))
    assert native.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")==fed["published_utc"]==release["published_utc"]
    assert F(release["change_percentage_points"])*100==25 and "25 basis points" in fed["fact"]
    assert release["direction"]=="increase" and "increased" in fed["fact"]
    for key in ("floor_pct","ceiling_pct"):
        assert operational[key]==release[key] and release[key]+"%" in fed["fact"]
    assert operational["effective_date"]=="2026-12-10" and fed["related_date"] is None
    us, il = load("Calendar.json")
    assert us["source_url"]==receipts[0]["url"] and us["seen_utc"]==receipts[0]["seen_utc"]
    assert [us["meeting_start"], us["meeting_end"]]==calendar["next_meeting"]==["2027-01-26","2027-01-27"]
    assert us["announcement_date"] is us["announcement_utc"] is il["announcement_utc"] is None
    assert boi["published_date"]=="2026-11-23" and boi["published_utc"] is None
    assert "3.25%" in boi["fact"] and "kept" in boi["fact"]
    assert boi["related_date"]==il["announcement_date"]=="2027-01-04"
    assert il["time_as_printed"]=="16:00" and il["future_effective_date"]=="2027-01-07"
    il_source=(HERE/"reversal/Source.md").read_text(encoding="utf-8")
    for link,moment in [(boi["url"],boi["seen_utc"]),(il["source_url"],il["seen_utc"])]:
        assert link in il_source and moment[11:19] in il_source
    return dict(verified_records=len(rows),market_links=0,calendars=2,independent_controls=count)


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site and
            sys.flags.isolated and sys.dont_write_bytecode):
        raise SystemExit("Use Python 3.12 -B -I -S")
    files=load("Release.json")["files"]
    for file, expected in files.items():
        assert digest(file)==expected,file
    assert len(load("Owners.json"))==3 and all(o["file"] in files for o in load("Owners.json"))
    print(json.dumps(verify()))
