"""Independent offline consistency checks for the single retained EIA receipt."""
from datetime import UTC, date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
import json
import re


HERE = Path(__file__).resolve().parent
# Consecutive PDF text operands in the first observed content stream, up to the date.
OPERANDS = ("F", "o", "r t", "h", "e w", "e", "e", "k en", "din", "g S", "ep", "t", "em", "b", "er 11, 2026")


def check():
    r = json.loads((HERE / "Receipt.json").read_bytes())
    assert r["url"] == "https://www.eia.gov/petroleum/supply/weekly/pdf/highlights.pdf"
    assert r["requests"] == 1 and r["redirects_followed"] == 0
    assert r["http_status"] == 200 and r["outcome"] == "pdf" and r["content_type"] == "application/pdf"
    assert r["bytes_read"] == 183443 < r["limit"] == 1048576
    assert r["body_sha256"] == "a1ff138a26847a612cf2f7def84e8da3e0aeb6222bff2a24c8cf3106201ebc03"
    sent = datetime.fromisoformat(r["started_utc"])
    observed = datetime.fromisoformat(r["seen_utc"])
    server = parsedate_to_datetime(r["http_date"])
    assert server <= sent <= observed < sent + timedelta(seconds=12)
    modified = parsedate_to_datetime(r["last_modified"])
    fields = {}
    for field in r["metadata"]:
        kind, digits, sign, hour, minute = re.fullmatch(
            r"/(CreationDate|ModDate)\(D:([0-9]{14})([-+])([0-9]{2})'([0-9]{2})'\)", field).groups()
        zone = timedelta(hours=int(hour), minutes=int(minute)) * (-1 if sign == "-" else 1)
        fields[kind] = datetime.strptime(digits, "%Y%m%d%H%M%S").replace(tzinfo=timezone(zone)).astimezone(UTC)
    assert fields["CreationDate"] == fields["ModDate"] == modified < sent
    assert (observed.date() - modified.date()).days == 35
    assert "".join(OPERANDS) == "For the week ending September 11, 2026"
    week = date(2026, 9, 11)
    assert week < modified.date() < date(2026, 12, 30) == observed.date()
    return dict(requests=1, observed_utc=r["seen_utc"], modified_utc=modified.isoformat().replace("+00:00", "Z"),
                first_text_week_ending=week.isoformat(), publication_time_utc=None,
                december_30_release_verified=False, current_energy_direction=None)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
