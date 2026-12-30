"""Offline coverage only. No prices selected, rankings, trades, returns or orders."""
import csv
import gzip
import hashlib
import json
import struct
import sys
from collections import Counter
from datetime import datetime, UTC
from decimal import Decimal
from pathlib import Path

assert __debug__ and sys.version_info[:2] == (3,12) and sys.dont_write_bytecode
here = Path(__file__).resolve().parent
lab = here.parents[2]
source = lab / "teams/tape/output"
fields = struct.Struct("<7d")


def checked(path, digest):
    with path.open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == digest, path.name
    return path


def data(path):
    return json.loads(path.read_bytes())


plan = data(checked(lab / "protocol.json", data(lab / "run01/receipt.json")["plan"]))["data"]
pins = plan["sources"]["solana"]
meta = data(checked(lab / "inputs/solana.json", pins["json"]))
assert meta["sha"] == pins["bin"] and meta["bar"] == "open high low close quote count takerQuote"
symbols = meta["symbols"]
assert symbols == [n+"USDC" for n in "BONK JUP ORCA PYTH RAY SOL WIF".split()]
t0, n = meta["start"], meta["hours"]
assert n == 17520 and t0 + n*3600 == meta["end"]
print("Archive UTC, end exclusive", *(datetime.fromtimestamp(t,UTC).isoformat() for t in (t0,meta["end"])))
manifest = checked(source / "SHA256SUMS", meta["source"]).read_text(encoding="ascii")
sums = {f:d for d,f in (line.split() for line in manifest.splitlines())}
audit = data(lab / "teams/tape/audit/report.json")
assert audit["status"] == "passed"
quality = {s:bytearray(n) for s in symbols}
stats = {s:Counter() for s in symbols}


def index(t):
    i, r = divmod(int(t)-t0,3600)
    assert r == 0
    return i


def entries(name):
    with gzip.open(checked(source / name, sums[name]), "rt", encoding="ascii", newline="") as f:
        yield from csv.DictReader(f)


for q in entries("quality.csv.gz"):
    i = index(q["t"])
    if not 0 <= i < n:
        continue
    s, state = q["symbol"], q["status"]
    assert quality[s][i] == 0 and state in {"before_start","inactive","ok","sparse"}
    stats[s][state] += 1
    # 1 missing, 2 recorded with idle first slot, 3 recorded active in first five minutes.
    quality[s][i] = 1 if state in {"before_start","inactive"} else 2 + (q["first_active"] == "0")

with checked(lab/"inputs/solana.bin", pins["bin"]).open("rb") as blob:
    for s in symbols:
        assert quality[s].count(0) == 0 and stats[s].total() == n
        filename = s + ".csv.gz"
        assert sums[filename] == audit["symbols"][s]["sha256_gzip"]
        it = ((index(r["t"]), r) for r in entries(filename) if 0 <= index(r["t"]) < n)
        for i,state in enumerate(quality[s]):
            raw = blob.read(fields.size)
            if state == 1:
                assert raw == bytes(fields.size)
                continue
            j, row = next(it)
            assert j == i
            assert raw == fields.pack(*(float(row[k]) for k in ("o","h","l","c","q","n","b")))
        assert next(it,None) is None
    assert blob.read(1) == b""

print("Market, missing before source, no-trade hours, recorded, idle first five minutes, incomplete weeks")
windows = range(168,n,6)
def complete(series,i):
    return series.find(b"\x01",i-168,i) == -1

for s,q in quality.items():
    print(s,stats[s]["before_start"],stats[s]["inactive"],n-q.count(1),q.count(2),
          sum(not complete(q,i) for i in windows))


def stamp(day):
    return index(datetime.fromisoformat(day+"T00:00Z").timestamp())


print("Span, planned, beyond tape, incomplete prior week, complete prior week, also 25 hours left")
for span,first,end in (("whole tape",168,n), ("prior check",stamp("2025-01-08"),n),
                       ("full",stamp("2025-08-01"),stamp("2026-12-28")),
                       ("recent",stamp("2026-08-01"),stamp("2026-12-28"))):
    assert 168 <= first < n <= end
    grid = range(first,end,6)
    inside = [i for i in grid if i < n]
    full = [i for i in inside if all(complete(q,i) for q in quality.values())]
    valid_time = [i for i in full if i+25 < n]
    print(span,len(grid),len(grid)-len(inside),len(inside)-len(full),len(full),len(valid_time))
    if span == "prior check":
        assert (len(grid),len(full)) == (2768,1810)
    if span == "full":
        # Availability diagnostic only. Never a preselection condition.
        for s,q in quality.items():
            gap = sum(1 in q[i+1:i+26] for i in valid_time)
            late = sum(1 not in q[i+1:i+26] and min(q[i+1],q[i+25]) == 2 for i in valid_time)
            print("Hypothetical 25-hour coverage",s,"gap",gap,"idle boundary only",late)

# One necessary size check only. No revaluation of either recorded quote.
prior = lab.parent / "pip-leap/architecture/small_quotes"
terms = data(prior / "Freeze.json")["terms"]
doc = checked(prior / "Plan.md", terms["files"]["Plan.md"]).read_text(encoding="utf-8")
assert "50,000-lamport allowances" in doc and "$61.29 per SOL and USDC at par" in doc
assert "all-in 62¢" in (lab / "progress50/Plan.md").read_text(encoding="utf-8")
allowance_micro = Decimal("61.29") * 50000 / 1000
cap_micro = 620000
assert terms["principal"] == cap_micro and allowance_micro == Decimal("3064.5")
assert 616935 + allowance_micro <= cap_micro < 616936 + allowance_micro
print("Illustrative USDC input before any other buy expense", int(cap_micro - allowance_micro))
