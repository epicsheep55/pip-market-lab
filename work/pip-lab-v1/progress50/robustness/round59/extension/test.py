from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import runpy


m = runpy.run_path(str(Path(__file__).with_name("module.py")))
leader, cuts = m["leader"], m["CUTS"]


def synthetic():
    rows = [
        dict(exit=cuts[0], symbol="ZEC", credit=".7", debit=".5", net=".2"),
        dict(exit="2025-09-01T00:00Z", symbol="ETH", credit=".8", debit=".5", net=".3"),
        dict(exit="2025-11-30T23:00Z", symbol="ETH", credit=".4", debit=".5", net="-.1"),
        dict(exit=cuts[1]),
        dict(exit="2025-12-02T01:00Z"),
    ]
    a, _ = leader(rows, cuts[0], cuts[1])
    assert a == dict(coin="ETH", gain="0.2", settled_n=3, latest_exit=rows[2]["exit"], tie_n=2)
    rows[3].update(symbol="XRP", debit=".5", credit="20", net="19.5")
    rows[4].update(symbol="SOL", debit=".5", credit=".4", net="-.1")
    assert a == leader(rows, cuts[0], cuts[1])[0]
    b, _ = leader(rows, cuts[1], cuts[2])
    assert b["coin"] == "XRP" and b["settled_n"] == 2 and b["gain"] == "19.5"
    c, _ = leader(rows, cuts[2], cuts[3])
    assert c == dict(coin="", gain="0", settled_n=0, latest_exit="", tie_n=0)
    assert leader(rows[4:], cuts[1], cuts[2])[0]["coin"] == ""
    selections = dict(B=a, C=b, D=c)
    assert m["rule_for"]("2025-11-30T23:00Z", selections) == ""
    assert m["rule_for"](cuts[1], selections) == "ETH"
    assert m["rule_for"](cuts[2], selections) == "XRP"
    assert m["rule_for"](cuts[3], selections) == ""
    try:
        m["rule_for"](cuts[1], dict(selections, B=dict(a, latest_exit=cuts[1])))
    except ValueError:
        pass
    else:
        raise AssertionError("same-hour outcome influenced exclusion")
    print("Boundary settlement, altered future, tied leader, losses, blank block and decision clocks verified")


def original_sales():
    source = m["SOURCE"]
    seal = (source / "Seal.json").read_bytes()
    assert sha256(seal).hexdigest() == m["SEAL"]
    inputs = (source / "Inputs.json").read_bytes()
    assert sha256(inputs).hexdigest() == json.loads(seal)["Inputs.json"]
    pins = json.loads(inputs)
    cases = {key: [] for key in m["CASES"]}
    for rule in m["RULES"]:
        folder = "source" if rule == "daily" else "ideas/round" + rule[1:]
        directory = source.parents[1] / folder
        if rule == "daily":
            digest = pins["source/Sales.csv"]
        else:
            data = (directory / "Agreement.json").read_bytes()
            assert sha256(data).hexdigest() == pins[folder + "/Agreement.json"]
            digest = json.loads(data)["files"]["Sales.csv"]
        raw = (directory / "Sales.csv").read_bytes()
        assert sha256(raw).hexdigest() == digest
        for row in csv.DictReader(raw.decode("utf-8-sig").splitlines()):
            if row["window"] != "full":
                continue
            if rule == "daily" and (row["mode"] != "daily" or row["signal"] != row["execution"]):
                continue
            cases[rule, row.get("feed", row.get("signal")), row["micro"]].append(row)
    return cases


def historical():
    cases = original_sales()
    results = m["analyze"](cases)
    json.dumps(results, allow_nan=False)
    assert len(results) == 52
    for index, block in enumerate("BCD"):
        cutoff = cuts[index+1]
        pending = sum(s["decision"] < cutoff <= s["exit"] for v in cases.values() for s in v)
        for key, rows in cases.items():
            pred = results["|".join(key)][block]
            prefix = [s for s in rows if s["exit"] < cutoff]
            assert pred == leader(prefix, cuts[index], cutoff)[0]
        print(block, "verified", len(results), "original-only leaders, excluded", pending,
              "outstanding rows,", Counter(v[block]["coin"] for v in results.values()))
    records = m["reference"]()
    paths = {}
    for key, rows in cases.items():
        blocked = {b: records[key + (prior,)]["coin"] for b, prior in zip("BCD", "ABC")}
        retained = [r for r in rows if not any(
            lo <= r["decision"] < hi and r["symbol"] == blocked[block]
            for block, lo, hi in zip("BCD", cuts[1:], cuts[2:]))]
        assert all(r in retained for r in rows if r["decision"] < cuts[1] <= r["exit"])
        paths[key] = dict(control=rows, skip=retained, blocked=blocked)
    assert m["check_paths"](cases, paths)
    key = next(k for k, rows in cases.items() if any(r["decision"] < cuts[1] <= r["exit"] for r in rows))
    bad = next(r for r in cases[key] if r["decision"] < cuts[1] <= r["exit"])
    paths[key]["skip"].remove(bad)
    try:
        m["check_paths"](cases, paths)
    except ValueError:
        print("All reference decisions verified and removal of a carried A purchase rejected")
    else:
        raise AssertionError("dropping an inherited purchase should have failed")


if __name__ == "__main__":
    synthetic()
    historical()
