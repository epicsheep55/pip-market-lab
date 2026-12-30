"""Offline checks of five retained observations. A feed stamp is not a quote timestamp."""
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
import json
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
OPEN = datetime(2026, 12, 30, 14, 30, tzinfo=UTC)
EXPECTED = datetime(2026, 12, 30, 19, tzinfo=UTC)


def need(test, message):
    if not test:
        raise ValueError(message)


def at(value):
    stamp = datetime.fromisoformat(value)
    need(stamp.tzinfo == UTC, "missing UTC")
    return stamp


def check():
    names = ("Market", "Top", "ReportReceipt", "CurrentReceipt", "Fed")
    data = {name: json.loads((ROOT / (name + ".json")).read_bytes()) for name in names}
    seen = {}
    last = OPEN
    for name in names:
        r = data[name]
        start, end = at(r["started_utc"]), at(r["seen_utc"])
        need(r["http_status"] == 200 and r["bytes"] > 0, name + " unavailable")
        need(last <= start <= end < EXPECTED, name + " outside observation interval")
        need(OPEN <= parsedate_to_datetime(r["header_date"]) <= end, name + " server clock")
        seen[name] = end
        last = end
    top, market, a, b = (data[n] for n in ("Top", "Market", "ReportReceipt", "CurrentReceipt"))
    need(at(market["newest"]) < OPEN and not market["dated_in_session"], "stale market feed")
    need(OPEN <= at(top["newest"]) <= seen["Top"] and top["dated_in_session"] == 8, "top feed")
    need(a["url"] == b["url"] and a["sha256"] == b["sha256"] ==
         "09dbefa62397e88590feac3379848e09c440eb5d88f471a8a0658d394277b8b6"
         and a["bytes"] == b["bytes"] == 1134261, "article changed")
    path = urlsplit(a["url"]).path
    need(path.startswith("/2026/12/29/"), "unexpected article path")
    tags = [at(row["reported_utc"]) for row in top["same_session"] if row["url"] == a["url"]]
    need(tags == [at("2026-12-30T17:05:46Z")] and OPEN < tags[0] <= seen["Top"], "feed clock")
    return dict(observer_count=len(seen), after_open_before_expected=True,
                observers_utc={name: stamp.isoformat().replace("+00:00", "Z") for name, stamp in seen.items()},
                seconds_before_expected=(EXPECTED - last).total_seconds(),
                article_path_day="2026-12-29", feed_stamp_utc="2026-12-30T17:05:46Z",
                same_article_digest=True, observation_gap_seconds=(seen["CurrentReceipt"] -
                    seen["ReportReceipt"]).total_seconds(), quote_time_utc=None, release_verified=False,
                limitation="A feed update does not establish a price observation or release time.")


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
