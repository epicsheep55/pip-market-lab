"""Offline Bitcoin sentiment proxy. Source https://alternative.me/crypto/fear-and-greed-index/"""

import argparse
import json
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = json.loads((HERE / "source.json").read_bytes())
CSV = HERE / "daily.csv"
DAY = 86400


def midnight(day):
    return int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())


def validated_rows(raw):
    """Validate the entire source and return the requested window in ascending order."""
    if sha256(raw).hexdigest() != SOURCE["raw_sha256"]:
        raise ValueError("Unexpected source checksum")
    doc = json.loads(raw)
    if doc["name"] != "Fear and Greed Index" or doc["metadata"]["error"] is not None:
        raise ValueError("Unexpected API response")
    if len(doc["data"]) != SOURCE["raw_rows"]:
        raise ValueError("Unexpected source count")
    first, last = midnight(SOURCE["first_day"]), midnight(SOURCE["last_day"])
    fetched = datetime.fromisoformat(SOURCE["retrieved_utc"]).timestamp()
    seen = set()
    rows = {}
    for entry in doc["data"]:
        t, value = entry["timestamp"], entry["value"]
        if not all(isinstance(s, str) and s.isascii() and s.isdecimal() for s in (t, value)):
            raise ValueError("Expected decimal strings")
        t, value = int(t), int(value)
        if t in seen or t % DAY or not 0 < t <= fetched or not 0 <= value <= 100:
            raise ValueError(f"Invalid or duplicate UTC day {t}")
        seen.add(t)
        if first <= t <= last:
            rows[t] = value
    gaps = set(range(first, last + DAY, DAY)) - rows.keys()
    if gaps != set(map(midnight, SOURCE["missing_days"])) or len(rows) != SOURCE["csv_rows"]:
        raise ValueError("Unexpected coverage")
    return dict(sorted(rows.items()))


def load_daily(*, rebuild=False):
    """Check that the export reproduces the pinned data, then return {UTC second: score}."""
    rows = validated_rows((HERE / SOURCE["raw_file"]).read_bytes())
    payload = ("t,value\n" + "".join(f"{t},{v}\n" for t, v in rows.items())).encode("ascii")
    if sha256(payload).hexdigest() != SOURCE["csv_sha256"]:
        raise ValueError("Unexpected generated export checksum")
    if rebuild:
        CSV.write_bytes(payload)
    if CSV.read_bytes() != payload:
        raise ValueError("Export differs from the source")
    return rows


def prior_day(rows, decision_epoch):
    """Return the preceding UTC day's value, or None for missing data."""
    return rows.get((decision_epoch // DAY - 1) * DAY)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true", help="regenerate daily.csv locally")
    data = load_daily(rebuild=parser.parse_args().rebuild)
    print(SOURCE["source"], SOURCE["attribution_url"])
    print(len(data), "days verified. Missing UTC dates", SOURCE["missing_days"])
