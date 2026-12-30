"""Independent read-only check of the second stock review. No operator imports."""
import ast
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
OP = LAB / "desks33/operator"


def pinned(path, digest):
    data = path.read_bytes()
    assert sha256(data).hexdigest() == digest, path.name
    return data


def verify():
    pinned(HERE / "verify.py", "10b6e964bb9b1a7ab7b7039228fa8f4d454e3b7b01b882e486a0fcb6ad3667eb")
    tree = ast.parse(pinned(OP / "stock_review.py", "541cb395f6fab5e18e36e7928671d0db22b7f99601960c7918920cabb5b58241"))
    pins = json.loads(pinned(OP / "Inputs2.json", "43a909e7a1f22ce2aab9dadde5c78d9eb026c8456aa6ee0dc11f7ff7cd7d94c7"))
    report = json.loads(pinned(OP / "StockReview.json", "1099a5f31eeaafc0ca0966ea57664397cc938e166218fedc8b4adcf8d9499736"))
    inventory = "world33/operator/Listings.json"
    rows = json.loads(pinned(LAB / inventory, pins[inventory]))["rows"]

    defs = {n.name: n for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef))}
    fields = [n.target.id for n in defs["Case"].body if isinstance(n, ast.AnnAssign)]
    assert fields == "listing reports macro schedule observer asof window matched".split()
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and ast.unparse(n.func) == "Case"]
    assert [ast.unparse(n) for n in calls] == ["Case(row, tuple(events), (broader,), calendar, observation, STAMP, window, True)"]
    assert "dated_item" not in defs and not any(isinstance(n, ast.Attribute) and n.attr == "market" for n in ast.walk(tree))
    for function in ("exchange", "relative", "liquidity", "expense", "downside"):
        returns = [n.value for n in ast.walk(defs[function]) if isinstance(n, ast.Return)]
        assert returns and all(isinstance(x, ast.Call) and ast.unparse(x.func) == "result"
                               and ast.literal_eval(x.args[0]) in {"gap", "stop"} for x in returns)

    def key(x):
        return x["country"], x["venue"], x["symbol"]

    links = {key(x) + (x["instrument_id"],) for e in report["events"] if e["state"] == "current" for x in e["listings"]}
    selected = [x for x in rows if x["country"] in {"IL", "US"} and
                key(x) + (x["issuer_id" if x["country"] == "US" else "figi"],) in links]
    stocks, totals = report["stocks"], report["summary"]
    assert len(links) == len(selected) == len(stocks) == len(set(map(key, stocks))) == 20
    assert set(map(key, selected)) == set(map(key, stocks))
    assert Counter((r["price_kind"], r["price"] is not None) for r in selected) == {("reference", True): 11, ("none", False): 9}
    assert all(r.get("volume") is None and "market" not in r for r in selected)
    assert report["live_authority"] is False and totals["orders"] == totals["qualified_exits"] == 0
    assert totals["market"] == sum(not e["listings"] and e["category"] == "macro" for e in report["events"]) == 2
    states = Counter(c["state"] for s in stocks for c in s["checks"])
    assert states == totals["states"] == {"checked": 54, "context": 73, "gap": 105, "stop": 8}
    counts = {}
    for role in ("status", "relative", "liquidity", "cost", "risk"):
        counts[role] = dict(Counter(c["state"] for s in stocks for c in s["checks"] if c["id"] == role))
        assert counts[role] == ({"gap": 18, "stop": 2} if role in {"status", "risk"} else {"gap": 20})
    for s in stocks:
        assert s["research_only"] is True and s["ready_to_trade"] is False and s["orders"] == 0
        assert len({c["id"] for c in s["checks"]}) == len(s["checks"]) == 12
        for field, state in (("gaps", "gap"), ("blocks", "stop")):
            assert s[field] == [c["id"] for c in s["checks"] if c["state"] == state]
    return dict(listings=20, historical_reference=11, price_missing=9, optional_market_field=False,
                macro_documents=2, checks=counts, all_states=dict(states), orders=0, qualified_exits=0, live_authority=False)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
