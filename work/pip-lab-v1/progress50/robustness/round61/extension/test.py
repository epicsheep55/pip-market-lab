"""Read-only reproduction of the hourly keys absent from PIP-426's matched extract."""
from collections import Counter
import csv
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
import io
import json
from pathlib import Path
import runpy
import sys


if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise RuntimeError("Run with Python 3.12 -B -I -S")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PRIOR = ROOT / "ideas/round59"
AGREEMENT = "8476698d630c2a72163514546deddd62ee9d14f9286b0b68b1d74c46b17b59eb"
READER = "8dadf909f2db4349ee9413749559cd751107d1778402919a4d09ba314a1c9c9d"
HOUR = 3600
OFFSETS = (-1, *range(1, 74))


def sha(data):
    return sha256(data).hexdigest()


def verified(path, digest):
    assert path.resolve() == path
    raw = path.read_bytes()
    assert sha(raw) == digest, path.name
    return raw


def project(picks, end):
    return {(symbol, d + offset * HOUR) for symbol, d in picks
            if d + 73 * HOUR < end for offset in OFFSETS}


def reproduce():
    agreement = json.loads(verified(PRIOR / "Agreement.json", AGREEMENT))
    freeze = json.loads(verified(PRIOR / "Freeze.json", agreement["freeze"]))
    local = freeze["local"]
    receipt = json.loads(verified(PRIOR / "recovery/Receipt.json", local["recovery/Receipt.json"]))
    assert local["recovery/Hours.csv"] == agreement["hours"] == receipt["files"]["Hours.csv"]
    assert receipt["inputs"]["progress50/ideas/round51/recovery/archive.py"] == READER
    reader = ROOT / "ideas/round51/recovery/archive.py"
    verified(reader, READER)
    old = runpy.run_path(str(reader))
    assert old["H"] == HOUR and old["CHOICES"] == agreement["schedule"] == receipt["choices"]
    assert old["LAB"] == ROOT.parent and agreement["hold_hours"] == 72
    picks, _ = old["schedule"]()
    feeds, end, iso = old["FEEDS"], old["U"], old["iso"]
    header = ["feed", "symbol", "hour", "open", "low", "close"]
    assert old["HEADER"] == header
    expected = {f: project(picks[f], end) for f in feeds}
    original = {f: set() for f in feeds}
    data = verified(PRIOR / "recovery/Hours.csv", agreement["hours"])
    archived = csv.DictReader(io.StringIO(data.decode("ascii")), strict=True)
    assert archived.fieldnames == header
    for row in archived:
        f, symbol = row["feed"], row["symbol"]
        t = int(datetime.fromisoformat(row["hour"]).timestamp())
        assert None not in row and iso(t) == row["hour"] and t % HOUR == 0
        assert (symbol, t) in expected[f] and (symbol, t) not in original[f]
        original[f].add((symbol, t))
        opening, low, close = (Decimal(row[k]) for k in header[3:])
        assert all(x.is_finite() for x in (opening, low, close)) and 0 < low <= min(opening, close)
    assert original == expected and sum(map(len, original.values())) == receipt["rows"]
    del data, archived, expected
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(header)
    counts = {}
    n = 0
    for f, signal in zip(feeds, reversed(feeds), strict=True):
        required = project(picks[signal], end)
        missing = required - original[f]
        # No request for any key already authenticated by the prior release.
        rows, errors = old["inspect"](missing, old[f](missing))
        assert not any(errors.values()) and rows.keys() == missing
        assert not missing & original[f] and required <= original[f] | rows.keys()
        for symbol, t in sorted(missing):
            writer.writerow((f, symbol, iso(t), *(format(x, "f") for x in rows[symbol, t])))
            n += 1
        for window, start in (("full", old["L"]), ("restart", old["R"])):
            scheduled = [(s, d) for s, d in picks[signal] if d >= start]
            usable = [(s, d) for s, d in scheduled if d + 73 * HOUR < end]
            keys = project(usable, end)
            added = keys & missing
            assert keys <= required and all(start - HOUR <= h < end for _, h in keys)
            assert keys == (keys & original[f]) | added
            counts["|".join((signal, f, window))] = dict(
                nominations=len(scheduled), in_horizon=len(usable), truncated=len(scheduled)-len(usable),
                appointments_needing_delta=sum(bool(project([p], end) & missing) for p in usable),
                required=len(keys), reused=len(keys & original[f]), delta=len(added),
                delta_by_symbol=dict(Counter(s for s, _ in added)), **errors)
    assert all(receipt["inputs"].get(k) == v for k, v in old["PINS"].items())
    payload = stream.getvalue().encode("ascii")
    assert payload.count(b"\n") == n + 1
    info = dict(agreement=AGREEMENT, freeze=agreement["freeze"], hours=agreement["hours"],
                prior_receipt=local["recovery/Receipt.json"], schedule=agreement["schedule"],
                reader=READER, program=sha(Path(__file__).read_bytes()),
                scope=sha((HERE.parent / "Scope.md").read_bytes()), files={"Delta.csv": sha(payload)},
                original_rows=receipt["rows"], rows=n, missing=0, invalid=0, duplicates=0,
                counts=counts, verified_input_count=len(old["PINS"]))
    return payload, (json.dumps(info, indent=2, sort_keys=True) + "\n").encode("ascii")


def test():
    assert project([("XRP", 0)], HOUR * 73) == set()
    assert project([("XRP", 0)], HOUR * 74) == {("XRP", i * HOUR) for i in (-1, *range(1, 74))}
    assert len(project([("XRP", 0), ("XRP", 6 * HOUR)], HOUR * 80)) == 80
    delta, receipt = reproduce()
    assert (HERE / "Delta.csv").read_bytes() == delta
    assert (HERE / "Receipt.json").read_bytes() == receipt
    print("Verified", json.loads(receipt)["rows"], "missing cross-feed hourly records")
    print("Delta.csv", sha(delta))
    print("Receipt.json", sha(receipt))


if __name__ == "__main__":
    test()
