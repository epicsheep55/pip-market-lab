"""Offline verification of one retained Census RSS date projection."""
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
URL = "https://www.census.gov/economic-indicators/indicator.xml"


def _utc(value):
    return parsedate_to_datetime(value).astimezone(UTC).isoformat().replace("+00:00", "Z")


def check():
    raw = (HERE / "Receipt.json").read_bytes()
    assert sha256(raw).hexdigest() == "f46eef6c5c5f6f2f8d305965bda0373b402e348fe27e6bf57059de6adc0c6e70"
    r = json.loads(raw)
    assert r["url"] == URL and r["requests"] == 1 and r["redirects"] == 0
    assert r["status"] == 200 and r["media_type"] == "application/xml" and r["root"] == "rss"
    assert r["size"] == 10996 < r["limit"] and r["elapsed_ms"] < 1000*r["timeout"]
    assert r["sha256"] == "2c550dcc8e791bcaf387b773d0f5f26f39586f0574e34e96ddfdec8356ba9c17"
    assert r["date_field_count"] == 20 and r["exact_fields"] == len(r["matched_fields"]) == 2
    # Both fields occur before the first RSS item in the witnessed projection.
    assert r["date_field_sample"][:2] == r["matched_fields"]
    assert [k for k, _ in r["matched_fields"]] == ["pubDate", "lastBuildDate"]
    assert {_utc(t) for _, t in r["matched_fields"]} == {"2026-12-30T17:00:01Z"}
    assert _utc(r["date_field_sample"][2][1]) == "2026-12-28T13:30:00Z"
    calendar = HERE.parents[3] / "desks33/windows/windows.py"
    assert sha256(calendar.read_bytes()).hexdigest() == "ce127388b80471329c378ea81a249a933b1c647d432bb23ed43c4438c5c632ab"
    w = run_path(str(calendar))["session_window"]("US", "2026-12-30T00:00:00Z")
    assert w["status"] == "scheduled" and w["session_kind"] == "standard"
    assert (w["start_utc"], w["end_utc"]) == ("2026-12-30T14:30:00Z", "2026-12-30T21:00:00Z")
    built = _utc(r["matched_fields"][1][1])
    assert w["start_utc"] < built < r["seen_utc"] < w["end_utc"]
    assert datetime.fromisoformat(r["seen_utc"]) >= datetime.fromisoformat(r["started_utc"])
    return dict(url=URL, seen_utc=r["seen_utc"], channel_build_utc=built,
                us_open_utc=w["start_utc"], us_end_utc=w["end_utc"],
                item_date_matches=r["exact_fields"] - 2, release_schedule_verified=False,
                same_day_release_verified=False, linked_requests=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
