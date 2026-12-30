"""Read-only check of six historical disclosures and explicit gaps."""
import json
from datetime import date
import hashlib
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent


def run():
    if not (__debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site):
        raise RuntimeError("use Python 3.12 -B -I -S")
    for name,pin in json.loads((HERE/"Pins.json").read_bytes()).items():
        path = (HERE/name).resolve()
        assert path.is_relative_to(HERE)
        assert hashlib.sha256(path.read_bytes()).hexdigest()==pin, name
    sys.path.insert(0,str(HERE))
    import trace
    from peer_drop import audit
    from critic import check
    docs = trace.artifacts()
    for name,expected in docs.items():
        assert json.loads((HERE/name).read_bytes())==expected
    eligible = audit.run()
    checked = check.run()
    events, records = docs["Events.json"],docs["Evidence.json"]
    assert [event["listings"][0] for event in events] == eligible["sample_keys"]
    assert checked["symbols"]==eligible["selected"] and checked["eligible"]==eligible["cohort"]==23
    coverage = json.loads((HERE/"Coverage.json").read_bytes())
    assert coverage["quarter_source"]==json.loads((trace.SECTOR/"Archive.json").read_bytes())
    assert coverage["web_queries"]==coverage["fresh_sources"]==coverage["new_sec_calls"]==0
    assert coverage["late_amendments_checked"] is False
    assert checked["current"]==0 and checked["historical"]==checked["distinct_accessions"]==6
    assert checked["adverse_rejected"]>=40
    for entry,event,proof in zip(coverage["sample"],events,records,strict=True):
        assert entry["event_id"]==event["id"]==proof["event_id"]
        assert entry["accession"]==proof["adsh"] and proof["adsh"] in event["fact"]
        assert entry["symbol"]==proof["symbol"] and entry["issuer_id"]==proof["issuer_id"]
        assert entry["primary_archive_consulted"]==proof["seen_utc"]==event["seen_utc"]
        age=(date.fromisoformat(coverage["asof"])-date.fromisoformat(event["published_date"])).days
        assert entry["age_days"]==age>coverage["latest_age_days"] and not entry["in_window"]
        assert entry["new_release_search"]=="unavailable" and entry["new_release_observed"] is None
    owners=json.loads((HERE/"Owners.json").read_bytes())
    assert [o["id"] for o in owners]==["robustness","peer_drop","critic"]
    assert all((HERE/o["file"]).is_file() for o in owners)
    for md in HERE.rglob("*.md"):
        for url in re.findall(r"\]\(([^)]+)\)",md.read_text(encoding="utf-8")):
            if url.startswith("https://www.sec.gov/"):
                continue
            path=(md.parent/url).resolve()
            assert path.is_relative_to(HERE.parents[1]) and path.is_file(),url
    return checked


if __name__=="__main__":
    print(json.dumps(run(),sort_keys=True))
