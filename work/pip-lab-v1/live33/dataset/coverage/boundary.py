"""PIP-468. Explain the exact difference between two archived key inventories."""

import csv
import hashlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PINS = {
    "progress50/ideas/round47/critic/Hours.csv":
        "75538133b6b2a8f9986de16a277a78515bcd4b953b930fc5f29aedfbd4334b57",
    "progress50/ideas/round59/recovery/Hours.csv":
        "b3bbd9bd15aaee94d78063784a79958e4702e1e2efed506874f421a28e6b4234",
    "progress50/ideas/round47/breadth/Choices.csv":
        "a6f95f569a17602519bd9ffe4b01dce407a70d57da38c93bf716b7fa827691e7",
    "relay128/ideas/breadth/Schedule.csv":
        "f194086a83480e943a079bb411b6e233962528cc6c8618a206c40de0d74fa53c",
}
END = int(datetime.fromisoformat("2026-12-01T00:00Z").timestamp())
H = 3600


def require(ok, message):
    if not ok:
        raise ValueError(message)


def pinned(name):
    with (ROOT / name).open("rb") as f:
        raw = f.read(3_000_000)
    require(hashlib.sha256(raw).hexdigest() == PINS[name], name)
    return raw


def hour_keys(path):
    rows = io.BytesIO(pinned(path))
    require(next(rows).startswith(b"feed,symbol,hour,"), "missing archive key columns")
    keys = set()
    for line in rows:
        # Hash the complete pinned file, parse only the three identifying fields.
        feed, symbol, t = line.split(b",", 3)[:3]
        key = (feed.decode("ascii"), symbol.decode("ascii"), t.decode("ascii"))
        require(key not in keys, "duplicate archive key")
        keys.add(key)
    return keys


def label(second):
    return datetime.fromtimestamp(second, timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def needed(feed, symbol, d, duration):
    if d + (1 + duration) * H >= END:
        return set()
    return {(feed, symbol, label(d + j * H)) for j in (-1, *range(1, duration + 2))}


def check():
    original, recovery, choices, schedule = PINS
    a, b = hour_keys(original), hour_keys(recovery)
    extra = a - b
    require(len(extra) == 26, "unexpected archive difference")
    nominations = {(feed, row["decision"]): row[feed]
                   for row in csv.DictReader(io.StringIO(pinned(choices).decode("ascii")))
                   for feed in ("kucoin", "binance")}
    fixed, traces = set(), []
    switched = {"kucoin": set(), "binance": set()}
    for feed, time, symbol, rising, duration in list(csv.reader(
            io.StringIO(pinned(schedule).decode("ascii"))))[1:]:
        require(nominations.pop((feed, time)) == symbol, "nomination changed")
        if not symbol:
            continue
        d = int(datetime.fromisoformat(time).timestamp())
        prior = needed(feed, symbol, d, 24)
        fixed.update(prior)
        current = needed(feed, symbol, d, int(duration))
        switched[feed].update((s, t) for _, s, t in current)
        if prior & extra:
            require(prior == extra and not current, "boundary did not explain complete difference")
            traces.append((feed, symbol, time, rising, duration))
    require(not nominations and fixed == a, "fixed 24h demand differs from archive")
    require(traces == [("kucoin", "TAO", "2026-11-29T18:00Z", "7", "72")], "unexpected cause")
    d = int(datetime.fromisoformat(traces[0][2]).timestamp())
    # Ignore the archive feed in this intersection to test either nomination
    # source on KuCoin. The later restart is a subset of this same calendar.
    hours = {(s, t) for _, s, t in extra}
    matches = {feed: len(seen & hours) for feed, seen in switched.items()}
    require(not any(matches.values()), "switched diagonal or crossed path still needs these hours")
    return {"fixed_keys": len(a), "recovery_keys": len(b), "fixed_only_keys": len(extra),
            "feed": "kucoin", "symbol": "TAO", "decision": label(d), "rising": 7,
            "reference": label(d - H), "entry": label(d + H),
            "fixed_expiry_inclusive": label(d + 25 * H), "switched_expiry": label(d + 73 * H),
            "exclusive_end": label(END), "switched_keys_needed_by_signal": matches}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
