"""PIP-526. Replay clock, provenance and date tests with no outside connections."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE=Path(__file__).resolve().parent
TESTS=("audit.py","critic/verify.py","overlap/verify.py","overlap/controls.py")
FILES=TESTS+("Original.txt","sessions.py","Owners.json","critic/First.json",
             "critic/Verified.json","overlap/dates.json","verify.py")


def hashes():
    return {p:sha256((HERE/p).read_bytes()).hexdigest() for p in FILES}


def compute():
    if not __debug__ or sys.version_info[:2]!=(3,12):
        raise ValueError("Python 3.12 with assertions required")
    files=hashes()
    audit,us,civil,il=[runpy.run_path(str(HERE/p))["verify"]() for p in TESTS]
    assert us==json.loads((HERE/"critic/Verified.json").read_bytes())
    assert us["sessions_sha256"]==files["sessions.py"]
    assert us["cases"]==4660 and not us["failures"]
    assert audit["scheduled"]["US"]["total"]==us["scheduled_sessions"]
    assert audit["scheduled"]["IL"]["total"]==il["eligible_boundaries"]
    assert audit["scheduled"]["IL"]["by_quarter"]==il["quarters"]
    assert audit["scheduled"]["IL"]["schedule_type"]==il["by_kind"]
    assert civil["days_checked"]==il["days_checked"]==365
    assert len(audit["synthetic"])==21
    assert hashes()==files
    return dict(sha256=files,audit=audit,independent_us=us,independent_il=il,civil_time=civil)


def verify():
    saved=json.loads((HERE/"Result.json").read_bytes())
    if hashes()!=saved["sha256"] or compute()!=saved:
        raise ValueError("Calendar, tests or normalized inputs changed")
    owners=json.loads((HERE/"Owners.json").read_bytes())
    assert [r["id"] for r in owners]==["validation","overlap","critic"]
    assert all(r["task"] and (HERE/r["file"]).is_file() for r in owners)
    a=saved["audit"]
    return dict(scheduled={k:v["total"] for k,v in a["scheduled"].items()},
                unpriced_inventory_rows=sum(v["states"]["missing_price"]
                    for v in a["observed"]["sources"].values()),
                separate_historical_rows=a["references"]["states"],
                eligible_market_closes=0,synthetic_examples=len(a["synthetic"]),
                us_controls=saved["independent_us"]["cases"],
                il_calendar_days=saved["independent_il"]["days_checked"])


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
