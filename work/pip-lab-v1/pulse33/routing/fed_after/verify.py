"""Local receipt checks. No web access or inference from the stock study."""
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from hashlib import sha256
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parent
PINS = {
    "Notice": "5819a0a47f2dfc6e07ca8eea666d807f3c64e8313eca2494aca14f9023021a57",
    "Minutes": "6b9dc5aff824b6fe611d678c7d4adc456fd16969948421ddce93cbaec9c1d5ee",
    "Outlook": "748ce7bb28594119e50bae80a12080e3072df2d422cd86bc2efa07a5aaf26943",
}

def check():
    release=datetime.fromisoformat("2026-12-30T14:00:00-05:00")
    assert release == datetime.fromisoformat("2026-12-30T19:00:00Z")
    assert release.astimezone(timezone(timedelta(hours=2))).hour==21
    data={}
    for name, pin in PINS.items():
        raw=(ROOT/(name+".json")).read_bytes()
        assert sha256(raw).hexdigest()==pin
        record=json.loads(raw)
        assert record["http_status"]==200
        assert release <= parsedate_to_datetime(record["last_modified"]) <= parsedate_to_datetime(record["header_date"])
        assert release < datetime.fromisoformat(record["started_utc"]) <= datetime.fromisoformat(record["seen_utc"])
        data[name]=record
    a,b=data["Minutes"],data["Outlook"]
    assert data["Notice"]["url"]=="https://www.federalreserve.gov/newsevents/pressreleases/monetary20261230a.htm"
    assert a["url"]==b["url"]=="https://www.federalreserve.gov/monetarypolicy/fomcminutes20261209.htm"
    assert a["bytes"]==b["bytes"] and a["last_modified"]==b["last_modified"] and a["sha256"]!=b["sha256"]
    return dict(unique_public_documents=2,observations=3,different_minutes_digests=True)

if __name__=="__main__":
    print(json.dumps(check()))
