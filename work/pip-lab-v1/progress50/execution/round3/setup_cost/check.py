"""Archived public receipt checks only. No strategy scoring."""
import json
from hashlib import sha256
from pathlib import Path

lab = Path(__file__).resolve().parents[4]
src = lab.parent / "pip-leap/architecture/small_quotes"
protocol = json.loads((lab / "protocol.json").read_bytes())["data"]
raw = (lab / "inputs/solana.json").read_bytes()
assert sha256(raw).hexdigest() == protocol["sources"]["solana"]["json"]
tape = json.loads(raw)
assert protocol["scenarios"][0] == ["standard", 20, 3100]
assert len(tape["symbols"]) == 7
terms = json.loads((src / "Freeze.json").read_bytes())["terms"]
release = json.loads((src / "released/comparison-12.json").read_bytes())
assert sha256((src / "Plan.md").read_bytes()).hexdigest() == terms["files"]["Plan.md"]
assert len(release["rows"]) == len(terms["symbols"]) == 12
assert terms["principal"] == 620000 and terms["slippage"] == 74
seen = []
for i, r in enumerate(release["rows"]):
    assert r["index"] == i and terms["symbols"][i] == r["asset"]
    assert r["asset"] + "USDC" in tape["symbols"]
    assert min(terms["utc"][i]) > tape["end"]
    if not r["paired"]:
        continue
    legs = []
    for suffix in ("open", "later"):
        name = f"{i:02d}-{suffix}.json"
        blob = (src / "observations" / name).read_bytes()
        assert sha256(blob).hexdigest() == release["files"][name]
        legs.extend(json.loads(blob)["legs"])
    buy, reverse, later = (x["q"] for x in legs)
    assert all(x["q"]["eligible"] and x["q"]["bps"] == 74 for x in legs)
    assert 1080 <= legs[2]["end"] - legs[1]["end"] <= 1320
    assert buy["amount"] == terms["principal"]
    assert buy["floor"] == reverse["amount"] == later["amount"] == r["lot"]
    assert reverse["floor"] == r["first"] and later["floor"] == r["last"]
    assert reverse["venue"]["labels"] != later["venue"]["labels"]
    assert {x["fee"] for x in r["scenarios"]} == {5000, 50000}
    assert {x["storage"] for x in r["scenarios"]} == {0, 754475, 1508950, 767350, 1521825}
    seen.append((r["asset"], r["lot"], r["first"], r["last"]))
assert seen == [("RAY", 459387, 609214, 608409), ("JUP", 3135701, 610040, 608570)]
print("2/12 paired, 0/12 during historical series", seen)
