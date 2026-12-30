"""Offline verification of the December 27–28 fixed Jupiter comparison."""
import ast, gzip, hashlib, json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

lab = Path(__file__).resolve().parents[4]
src = lab.parent / "pip-leap/architecture/small_quotes"


def pinned(path, digest):
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == digest
    return data


def mapping(data, name):
    node, = [n for n in ast.parse(data).body if isinstance(n, ast.Assign)
             and getattr(n.targets[0], "id", "") == name]
    return ast.literal_eval(node.value)


names = json.loads(pinned(lab / "inputs/solana.json", "e5ee0a9524cb263600c9584324fe5a3b4f84133a5fd9482ec6382f24e40638ef"))
q = json.loads(pinned(src / "released/comparison-12.json", "3acf05a2dbd847bd384b38d62ee168a436ffe5827d5602c3bda1e28dc5777d01"))
t = json.loads(pinned(src / "Freeze.json", q["pin"]))["terms"]
mints = mapping(pinned(src / "terms.py", t["files"]["terms.py"]), "MINTS")
issuer = pinned(src.parent / "access/discover.py", t["issuers"])
pinned(src.parent / "access/Method.md", mapping(issuer, "DOC"))
assert set(mints) == {"USDC", "RAY", "JUP", "PYTH"} and len(set(mints.values())) == 4
assert all(mapping(issuer, "KEYS")[k] == v for k, v in mints.items())
assert len(names["symbols"]) == 7 and all(k + "USDC" in names["symbols"] for k in t["symbols"])
assert q["halted"] and len(q["rows"]) == 12 and t["principal"] == 620000
missing = Counter()
for i, r in enumerate(q["rows"]):
    assert r["asset"] == t["symbols"][i] and r["index"] == i
    if not r["paired"]:
        assert all(r[k] is None for k in ("lot", "first", "last"))
        assert r["open"]["requests"] == r["later"]["requests"] == 0
        missing[r["asset"]] += 1
        continue
    legs = []
    for stage, start in zip(("open", "later"), t["utc"][i], strict=True):
        file = f"{i:02}-{stage}.json"
        record = json.loads(pinned(src / "observations" / file, q["files"][file]))
        key = f"{i:02}-{stage}.start"
        assert record["start"] == q["files"][key]
        marker = json.loads(pinned(src / "observations" / key, record["start"]))
        assert (marker["index"], marker["stage"], marker["pin"]) == (i, stage, q["pin"])
        assert record["attested"] and record["reason"] == "priced"
        for sent, leg in zip(record["sent"], record["legs"], strict=True):
            assert start <= sent <= leg["end"] < start + 120
            legs.append(leg)
    buy, a, b = [leg["q"] for leg in legs]
    assert all(x["eligible"] and x["bps"] == 74 for x in (buy, a, b))
    assert [x["action"] for x in (buy, a, b)] == ["buy", "initial", "later"]
    assert buy["amount"] == 620000 and buy["floor"] == a["amount"] == b["amount"] == r["lot"]
    assert (a["out"], a["floor"], b["out"], b["floor"]) == (r["initial_stated"], r["first"], r["later_stated"], r["last"])
    assert a["venue"]["router"] == b["venue"]["router"] == "metis"
    assert a["venue"]["labels"] != b["venue"]["labels"] and [x["venue"]["count"] for x in (a, b)] == [2, 4]
    assert legs[2]["end"] - legs[1]["end"] == r["gap_seconds"]
    print(r["asset"], r["lot"], round(r["gap_seconds"], 3),
          [(datetime.fromtimestamp(x["end"], timezone.utc).isoformat(), x["q"]["out"], x["q"]["floor"]) for x in legs])
assert missing == {"RAY": 3, "JUP": 3, "PYTH": 4}
print("Unobserved", dict(missing))

data = gzip.decompress((lab / "teams/onchain/quotes/sources/Results.json.gz").read_bytes())
assert hashlib.sha256(data).hexdigest() == "20f0535d6e76e2eb5f2f306730e0a84de05f6e5ce33199ac9926b5246a2a42bb"
sheet, = [s for s in json.loads(data)["sheets"] if s["amounts"][0] == 620000]
assert len(sheet["rows"]) == 66 and all(r["small"]["amount"] == 620000 for r in sheet["rows"])
print("Modeled pools only", Counter((r["symbol"], "missing bank" if r["opening"] is None else
      "unpriced" if r["small"]["sale"] is None else "priced") for r in sheet["rows"]))
