"""Read only historical public prices and source inventories. No portfolio data."""
import csv
import hashlib
import json
import struct
from datetime import UTC, datetime
from pathlib import Path

lab = Path(__file__).resolve().parents[4]
bar = struct.Struct("<7d")


def read(name):
    return json.loads((lab / name).read_bytes())


def digest(name):
    with (lab / name).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def epoch(date):
    return int(datetime.fromisoformat(date).replace(tzinfo=UTC).timestamp())


def hourly(start, stop):
    return range(epoch(start), epoch(stop), 3600)


duration = read("teams/duration/protocol.json")["frozen"]["round1"]
hold = read("teams/hold_extension/plan.json")["sealed"]["inputs_relative_to_lab"]
for suffix in ("bin", "json", "jsonl"):
    key = "inputs/majors." + suffix
    assert duration[key] == hold[key] == digest(key)
for suffix in ("bin", "json"):
    key = "inputs/solana." + suffix
    assert hold[key] == digest(key)
major = read("inputs/majors.json")
names = major["symbols"]
times = hourly("2024-07-01", "2026-08-01")
assert (times.start, times.stop, len(times)) == (major["start"], major["end"], major["hours"])
assert digest("../pip-leap/architecture/manifest.json") == major["source"]
assert digest("inputs/majors.bin") == major["sha"]
data = (lab / "inputs/majors.bin").read_bytes()
assert len(data) == len(times) * len(names) * bar.size
assert all(min(o, h, l, c, q, n) > 0 for o, h, l, c, q, n, _ in bar.iter_unpack(data))
print("Majors", names, len(times), "hours. Other basket", read("inputs/solana.json")["symbols"])
solana = read("inputs/solana.json")
assert not set(solana["symbols"]) & set(names)
assert (solana["start"], solana["end"]) == (epoch("2024-12-01"), epoch("2026-12-01"))

venue = read("venue_public/Manifest.json")
other = hourly("2025-07-25", "2026-12-28")
for name in names:
    file = name.removesuffix("USDT") + ".csv"
    assert digest("venue_public/" + file) == venue["files"][file]
    with (lab / "venue_public" / file).open() as f:
        for row, t in zip(csv.DictReader(f), other, strict=True):
            assert int(row["epoch"]) == t
print("KuCoin hours per asset", len(other), "overlap", sum(t in other for t in times),
      "Binance before KuCoin", sum(t < other.start for t in times))

pins = read("teams/extension_history/Design.json")["sealed"]["sha256_relative_to_work"]
for path in ("fresh2/hours.bin", "fresh2/Prepared.json", "teams/legacy/results/sources.csv",
             "teams/legacy/results/outages.csv"):
    assert digest(path) == pins["pip-lab-v1/" + path]
early = read("fresh2/Prepared.json")["rows"]
hours = len(hourly("2018-01-01", "2020-01-01"))
with (lab / "fresh2/hours.bin").open("rb") as f:
    for name in sorted(early):
        block = f.read(hours * bar.size)
        assert len(block) == hours * bar.size
        assert sum(row[0] > 0 for row in bar.iter_unpack(block)) == early[name]
    assert f.read(1) == b""
print("Early", early, "absent asset-hours", 7 * hours - sum(early.values()))
with (lab / "teams/legacy/results/sources.csv").open() as f:
    rows = list(csv.DictReader(f))
files = {Path(r["path"]).stem for r in rows}
months = {datetime.fromtimestamp(t, UTC).strftime("%Y-%m") for t in hourly("2020-01-01", "2024-02-01")}
legacy = {name.split("-")[0] for name in files}
assert len(files) == len(rows) == 343
assert files == {s + "-1h-" + m for s in legacy for m in months}
for row in rows:
    file = lab.parent / row["path"]
    assert file.parent in (lab.parent / "pip-leap/architecture/origins/archive",
                            lab.parent / "pip-leap/architecture/origins/quarantine",
                            lab.parent / "pip-eight-evidence/macro-archive")
    assert digest(file) == row["archive_sha256"]
    assert digest(file.with_suffix(".zip.CHECKSUM")) == row["checksum_sha256"]
missing = 7 * len(hourly("2020-01-01", "2024-02-01")) - sum(int(r["valid"]) for r in rows)
with (lab / "teams/legacy/results/outages.csv").open() as f:
    assert missing == sum(1 for _ in csv.DictReader(f))
print("Legacy", sorted(legacy), "absent asset-hours", missing)

audit = "teams/sector_inputs/Audit.json"
assert digest(audit) == read("teams/extension_transfer/source_check.json")["sealed"]["upstream_audit"]
release = read(audit)["release_sha256"]
for file, sha in release.items():
    assert digest("sectors/" + file) == sha
for group, meta in read("sectors/Prepared.json")["groups"].items():
    seen = dict.fromkeys(meta["coverage"], 0)
    dates = hourly("2024-01-01", "2026-12-01")
    previous = ("", 0)
    matched = 0
    with (lab / "sectors" / meta["file"]).open() as f:
        rows = csv.reader(f)
        next(rows)
        for name, timestamp, *prices in rows:
            t = int(timestamp)
            assert t in dates and (name, t) > previous
            previous = (name, t)
            seen[name] += 1
            if t in times and name in names:
                i = names.index(name) * len(times) + times.index(t)
                assert tuple(map(float, prices)) == bar.unpack_from(data, i * bar.size)[:4]
                matched += 1
    assert seen == {s: x["active"] for s, x in meta["coverage"].items()}
    assert matched == len(set(seen) & set(names)) * len(times)
    print(group, seen, "missing asset-hours", 7 * len(dates) - sum(seen.values()), "same OHLC", matched)
