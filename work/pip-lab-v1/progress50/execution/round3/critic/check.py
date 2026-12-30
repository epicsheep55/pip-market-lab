"""Verify archived Binance tape provenance only. Never import the experiment."""
import csv, gzip, hashlib, json, struct
from pathlib import Path

lab = Path(__file__).resolve().parents[4]
tape = lab / "teams/tape/output"
meta = json.loads((lab / "inputs/solana.json").read_bytes())
raw = lab / "inputs/solana.bin"
review = json.loads((lab / "teams/tape/audit/report.json").read_bytes())
old = json.loads((lab / "teams/sibling/frozen.json").read_bytes())["spec"]
def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

assert review["status"] == "passed"
assert set(meta) == set("bar end group hours sha source start symbols".split())
assert meta["symbols"] == [s+"USDC" for s in old["coins"]]
assert meta["group"] == "solana" and meta["bar"] == "open high low close quote count takerQuote"
assert (meta["start"], meta["end"], meta["hours"]) == (1733011200,1796083200,17520)
assert digest(raw) == meta["sha"] and digest(tape/"SHA256SUMS") == meta["source"]
pins = {name: sha for sha,name in map(str.split,(tape/"SHA256SUMS").read_text().splitlines())}
assert pins == old["native"]
holes = {}
with raw.open("rb") as b:
    for s in meta["symbols"]:
        path = tape / (s+".csv.gz")
        audit = review["symbols"][s]
        assert digest(path) == pins[path.name] == audit["sha256_gzip"]
        with gzip.open(path,"rt",encoding="ascii") as f:
            rows = csv.reader(f)
            assert next(rows) == list("tohlcqnb")
            hour, missing, total = meta["start"], 0, 0
            for t, *bar in rows:
                total += 1
                tm = int(t)
                if not meta["start"] <= tm < meta["end"]:
                    continue
                while hour < tm:
                    assert b.read(56) == bytes(56)
                    missing += 1
                    hour += 3600
                assert tm == hour and b.read(56) == struct.pack("<7d", *map(float,bar))
                hour += 3600
            assert hour == meta["end"] and total == audit["hourly_rows_matched"]
            holes[s] = missing
    assert not b.read(1)
cross = json.loads((lab/"teams/asset_identity/Audit.json").read_bytes())["join_diagnostic"]
assert cross["same_label_different_mint"] == 10 and cross["same_label"] == 30
print(len(holes),"series. Zero placeholders", holes, "total",sum(holes.values()))
print("Observed", len(holes)*meta["hours"] - sum(holes.values()))
