"""PIP-383, metadata only. Print the deterministic receipt, no market files opened."""
from collections import Counter
from datetime import datetime, UTC
from hashlib import sha256
import json
from pathlib import Path

root = Path(__file__).resolve().parents[4]
inputs = {}


def read(name):
    data = (root / name).read_bytes()
    inputs[name] = sha256(data).hexdigest()
    return json.loads(data) if name.endswith(".json") else data.decode("utf-8")


def iso(epoch):
    return datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%dT%H:%MZ")


def clock(first, end):
    reviews = range(first + 168*3600, end, 6*3600)
    fits = [d for d in reviews if d + 25*3600 < end]
    return dict(warmup_start=iso(first), end_exclusive=iso(end), reviews=len(reviews),
                first_decision=iso(fits[0]), last_decision=iso(fits[-1]), eligible=len(fits),
                first_entry=iso(fits[0]+3600), last_entry=iso(fits[-1]+3600),
                last_full_exit=iso(fits[-1]+25*3600), last_review=iso(reviews[-1]))


ideas = "progress50/ideas/"
a = read("inputs/majors.json")
b = read("later_archive/Manifest.json")
k = read("venue_public/Manifest.json")
v = read("teams/venue_archive_check/Verified-20261228T231500Z.json")
base = read(ideas + "retest/round2/Summary.json")
prior = read(ideas + "round2/Coverage.json")
assert a["symbols"] == base["symbols"] and a["hours"] == base["hours_each"] == 18264
assert base["internal_gaps_each"] == 0 and b["complete"] and len(b["sources"]) == 28
origins = Counter(r["origin"] for r in b["sources"])
for pair in a["symbols"]:
    start = a["end"]
    for r in sorted((r for r in b["sources"] if r["symbol"] == pair), key=lambda r:r["month"]):
        assert f"/data/spot/monthly/klines/{pair}/1h/" in r["archive"]
        assert iso(start) == r["month"] + "-01T00:00Z" and r["missing"] == r["inactive"] == 0
        assert r["bars"] == r["hours"]
        start += r["hours"] * 3600
    assert start == prior["calendars"]["matched"]["end_epoch"]
end = start
assert inputs["venue_public/Manifest.json"] == v["manifest_sha256"] and v["complete_coverage"]
assert set(k["missing"]) == set(v["markets"]) == set(prior["coverage"])
assert all(not x for x in k["missing"].values()) and len(v["ledger"]) == 63
first = min(x["start"] for x in v["ledger"])
tail = max(x["stop_exclusive"] for x in v["ledger"])
assert all(k["files"][s+".csv"] == m["sha256"] for s,m in v["markets"].items())
assert (tail-first)//3600 == v["shared_hours"] == 12504
pairs = sorted(set(a["symbols"]) & {s+"USDT" for s in v["markets"]})
assert pairs == a["symbols"] and first > a["start"] and end < tail
paired = (end-first)//3600
assert all(r["paired"] == paired for r in prior["coverage"].values())
assert read("inputs/solana.json")["symbols"] == [s+"USDC" for s in "BONK JUP ORCA PYTH RAY SOL WIF".split()]
for name in ("residual", "recovery", "steady", "expansion", "critic"):
    read(ideas + name + "/round2/Note.md")
snap = read(ideas + "breadth/round2/Note.md")
assert "477 of 648" in snap and "171 remaining hours" in snap
assert end+477*3600+171*3600 == tail
assert end+(477+168)*3600 < tail and (477+168+5)//6*6 == 648
out = dict(task="PIP-383", inputs=inputs, timezone="UTC", quote="USDT", interval="1h",
           venues=["Binance spot", "KuCoin spot"], paired_symbols=pairs, outside_baseline=[],
           binance=dict(first=iso(a["start"]), end_exclusive=iso(end), original_archives=base["archives"],
                        extension_archives=len(b["sources"]), extension_origins=dict(origins),
                        reused=28-origins["data.binance.vision"], derived_feature_rows=base["feature_rows"]),
           kucoin=dict(first=iso(first), end_exclusive=iso(tail), pages=len(v["ledger"])),
           shared=dict(hours_per_pair=paired, paired_hours=paired*len(pairs),
                       distinct_closes=sum(x["different_close"] for x in prior["coverage"].values())),
           full=clock(first,end), restart=clock(prior["calendars"]["matched_restart"]["history_epoch"],end),
           disconnected_december=dict(missing_per_pair=477, paired_hours_per_pair=171,
                                      first_review_after_warmup=iso(tail), eligible=0),
           exclusions=["Binance copies and derived features", "USDC versus USDT",
                       "daily versus hourly", "single-venue observations"])
print(json.dumps(out, indent=2, sort_keys=True))
