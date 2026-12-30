"""Read the two saved public archives in small blocks. No pricing decisions."""
import csv
from datetime import UTC, datetime
from hashlib import file_digest
import json
from math import isfinite
from pathlib import Path
from struct import Struct


lab = Path(__file__).resolve().parents[4]
base = lab / "solana_history"
target = {"BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"}


def epoch(day):
    return int(datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp())


def digest(path):
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


start = epoch("2025-07-25")
stop = epoch("2026-12-28")
end = epoch("2026-12-01")
print("Study hours", (stop - start) // 3600, "post-archive hours", (stop - end) // 3600)
archives = sorted((base / "archive").rglob("*.zip"))
assert len(archives) == 99
for archive in archives:
    checksum = archive.with_suffix(".zip.CHECKSUM")
    assert checksum.read_text(encoding="ascii").split() == [digest(archive), archive.name]
prepared = json.loads((base / "Prepared.json").read_text())["groups"]["three"]
prices = base / "three.csv"
assert digest(prices) == prepared["sha256"]
initial = epoch("2024-03-01")
expected = {}
with prices.open(encoding="ascii", newline="") as source:
    rows = csv.reader(source)
    assert next(rows) == ["symbol", "utc", "open", "high", "low", "close"]
    for symbol, stamp, *values in rows:
        assert int(stamp) == expected.get(symbol, initial)
        expected[symbol] = int(stamp) + 3600
        o, h, l, c = map(float, values)
        assert all(map(isfinite, (o, h, l, c))) and 0 < l <= min(o, c) <= max(o, c) <= h
assert set(expected) == set(prepared["coverage"]) and set(expected.values()) == {end}
assert set(expected) == {item.name.split("-")[0] for item in archives}
print("three.csv", sorted(expected), (end - initial) // 3600, "hours each")
print("Missing bases", sorted(target - {s.removesuffix("USDT") for s in expected}))

inputs = lab / "inputs"
meta = json.loads((inputs / "solana.json").read_text())
raw = inputs / "solana.bin"
bar = Struct("<7d")
assert digest(raw) == meta["sha"]
assert meta["start"] == epoch("2024-12-01") and meta["end"] == end
assert meta["hours"] * 3600 == end - meta["start"]
assert raw.stat().st_size == bar.size * meta["hours"] * len(meta["symbols"])
print("Missing bases", sorted(target - {s.removesuffix("USDC") for s in meta["symbols"]}))
with raw.open("rb") as source:
    for symbol in meta["symbols"]:
        counts = [0, 0]
        for i in range(meta["hours"]):
            record = bar.unpack(source.read(bar.size))
            if not any(record):
                continue
            o, h, l, c, q, n, b = record
            assert all(map(isfinite, record)) and 0 < l <= min(o, c) <= max(o, c) <= h
            assert q > 0 and n > 0 and n.is_integer() and 0 <= b <= q
            counts[int(meta["start"] + i * 3600 >= start)] += 1
        print(symbol, "pre-study / study", counts)

with (inputs / "solana.jsonl").open(encoding="ascii") as features:
    count = 0
    for line in features:
        hour, mood, records = json.loads(line)
        assert hour == 168 + 6 * count and len(records) == len(meta["symbols"])
        count += 1
    assert count == len(range(168, meta["hours"], 6))
    print("Derived six-hour feature rows", count)

for name in ("crypto_feeds", "venue_sources"):
    folder = lab / "teams" / name
    paths = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
    print(name, len(paths), paths)
