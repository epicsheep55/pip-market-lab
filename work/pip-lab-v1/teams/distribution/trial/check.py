"""D5 invented examples. Run offline on the fixtures only. No raw file import."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json

HERE = Path(__file__).resolve().parent
M, I, H = "Match", "Investigate", "Hold"


def example():
    bridge = {"a": "A2", "b": "B4", "c": "C6"}
    reference = [
        ("a", "0012", "Navy / S", 2100, 12, 4),
        ("b", "0013", "Navy / M", 2600,  6, 7),
        ("c", "0014", "Clay / S", 2400,  5, 9),
    ]
    old, new = [], []
    for location, k in (("North", 4), ("South", 5)):
        for row in reference:
            code, sku, option, price = row[:4]
            fields = dict(sku=sku, option=option, price_cents=price, location=location, on_hand=row[k])
            old.append(dict(id=code, **fields))
            new.append(dict(id=bridge[code], **fields))
    return dict(old=old, new=new, bridge=bridge, minute_utc=[600, 600],
                basis=["on_hand", "on_hand"], currency=["USD", "USD"],
                complete_window=False, movements=[])


def event(tag, minute, code, location, delta):
    return dict(ref=tag, minute=minute, id=code, location=location, change=delta)


def fixtures():
    trials = []

    def record(title, expected, facts, note=""):
        trials.append(dict(index=len(trials)+1, name=title, real_action=expected,
                           hidden_condition=note, inputs=deepcopy(facts)))
    f = example()
    record("Same time", M, f)
    f["new"].reverse()
    record("Reordered rows", M, f)
    f = example()
    f.update(minute_utc=[600, 620], complete_window=True,
             movements=[event("D1", 605, "a", "North", -3), event("R1", 615, "b", "North", 2)])
    f["new"][0]["on_hand"] = 9
    f["new"][1]["on_hand"] = 8
    record("Dispatch and receipt", M, f)
    f["movements"] = [event("D1", 600, "a", "North", -3), event("R1", 620, "b", "North", 2)]
    f["new"][0]["on_hand"] = 12
    record("Window boundaries", M, f)
    f = example()
    f["new"][0]["on_hand"], f["new"][1]["on_hand"] = 6, 12
    record("Stock swapped", I, f)
    f = example()
    for i in (0, 3):
        f["new"][i]["price_cents"], f["new"][i+1]["price_cents"] = 2600, 2100
    record("Prices swapped", I, f)
    f = deepcopy(trials[2]["inputs"])
    f["new"][0]["on_hand"], f["new"][1]["on_hand"] = 12, 5
    record("Wrong dispatch item", I, f)
    f = example()
    for i in (0, 3):
        f["new"][i]["sku"] = "12"
    record("Leading zeros lost", I, f)
    f = example()
    f["new"][0]["id"] = "Z9"
    record("Replacement key", I, f)
    f = example()
    for i in (0, 3):
        f["new"][i]["option"], f["new"][i+1]["option"] = "Navy / M", "Navy / S"
    record("Option labels swapped", I, f)
    f = example()
    f["new"].append(deepcopy(f["new"][0]))
    record("Destination duplicate", H, f)
    f = deepcopy(trials[2]["inputs"])
    f["complete_window"] = False
    record("Movement coverage unknown", H, f)
    f = example()
    f["basis"][1] = "available"
    record("Stock basis changed", H, f)
    f = example()
    f["currency"][1] = "EUR"
    record("Price currency changed", H, f)
    f = example()
    f["bridge"]["b"] = "A2"
    record("Ambiguous mapping", H, f)
    f = example()
    f["new"][0]["price_cents"] = None
    record("Missing price", H, f)
    f = deepcopy(trials[2]["inputs"])
    f["movements"].append(deepcopy(f["movements"][0]))
    record("Repeated movement", H, f)
    f = example()
    for side in ("old", "new"):
        for index in (0, 3):
            f[side][index]["price_cents"] = 210
    record("Two wrong source prices", I, f, "Price should be 2100 cents in both files.")
    f = example()
    f["minute_utc"] = [600, 620]
    f["complete_window"] = True
    record("Omitted dispatch", I, f, "North 0012 shipped three units. The event list is incomplete despite its declaration.")
    f = example()
    for index in (0, 3):
        f["new"][index]["price_cents"] = 2350
    record("Undeclared repricing", M, f, "A price increase of 250 cents was intended and approved outside the brief.")
    return trials


def totals(data):
    def metrics(rows):
        stock = Counter()
        price = 0
        for row in rows:
            if not isinstance(row["price_cents"], int) or not isinstance(row["on_hand"], int):
                return None
            stock[row["location"]] += row["on_hand"]
            price += row["price_cents"]
        return len(rows), price, dict(stock)
    a, b = metrics(data["old"]), metrics(data["new"])
    if a is None or b is None:
        return H
    return M if a == b else I


def compare(data, use_movements):
    bridge = data["bridge"]
    origin, destination = data["old"], data["new"]
    if data["basis"] != ["on_hand", "on_hand"] or data["currency"] != ["USD", "USD"]:
        return H, ["Different units or currencies"]
    if (not origin or not destination or len(set(bridge.values())) != len(bridge)
            or set(bridge) != {row["id"] for row in origin} or not all(bridge.values())):
        return H, ["Missing or ambiguous mapping"]
    for side in (origin, destination):
        keys = set()
        for row in side:
            key = row["id"], row["location"]
            if (key in keys or not all(key) or not row["sku"] or not row["option"]
                    or type(row["price_cents"]) is not int or type(row["on_hand"]) is not int):
                return H, ["Repeated key or missing value"]
            keys.add(key)
    expected = {(bridge[x["id"]], x["location"]): dict(x) for x in origin}
    observed = {(x["id"], x["location"]): x for x in destination}
    start, end = data["minute_utc"]
    if end < start or (end > start and not (use_movements and data["complete_window"])):
        return H, ["Snapshots lack a shared cutoff or a confirmed bridge"]
    if end > start:
        seen = set()
        for item in data["movements"]:
            ref = item["ref"]
            if (not ref or ref in seen or type(item["change"]) is not int
                    or type(item["minute"]) is not int):
                return H, ["Missing or duplicated movement reference or value"]
            seen.add(ref)
            if start < item["minute"] <= end:
                key = bridge.get(item["id"]), item["location"]
                if key not in expected:
                    return H, ["Movement has no matching product at the named location"]
                expected[key]["on_hand"] += item["change"]
    differences = []
    for key in sorted(set(expected) | set(observed)):
        if key not in observed:
            differences.append(f"{key} missing destination")
        elif key not in expected:
            differences.append(f"{key} unexpected destination")
        else:
            for field in ("price_cents", "on_hand", "option", "sku"):
                before, after = expected[key][field], observed[key][field]
                if before != after:
                    differences.append(f"{key} {field}, expected {before!r}, saw {after!r}")
    return (I, differences) if differences else (M, [])


def main():
    cases = fixtures()
    results = []
    assert len(cases) == 20
    for t in cases:
        f = t["inputs"]
        observed, messages = compare(f, True)
        results.append(dict(index=t["index"], name=t["name"], real_action=t["real_action"],
                            totals=totals(f), direct=compare(f, False)[0], movement=observed,
                            findings=messages, hidden_condition=t["hidden_condition"]))
    summary = {}
    for label in ("totals", "direct", "movement"):
        matches = [x["index"] for x in results if x[label] == x["real_action"]]
        summary[label] = {
            "correct_of_17": sum(i <= 17 for i in matches), "correct_of_20": len(matches),
            "incorrect": [x["index"] for x in results if x["index"] not in matches],
            "missed_defects": [x["index"] for x in results if x[label] == M and x["real_action"] == I],
            "unnecessary_investigations": [x["index"] for x in results if x[label] == I and x["real_action"] == M],
            "held": [x["index"] for x in results if x[label] == H]}
    assert summary["movement"]["incorrect"] == [18,19,20]
    assert summary["movement"]["missed_defects"] == [18,19]
    assert all(results[i-1]["direct"] == H and results[i-1]["movement"] != H for i in (3, 4, 7))
    for name, data in (("Cases.json", cases), ("Outcomes.json", dict(summary=summary, cases=results))):
        (HERE / name).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    hashes = {name: sha256((HERE / name).read_bytes()).hexdigest() for name in
              ("Plan.md", "check.py", "Cases.json", "Outcomes.json")}
    (HERE / "Receipt.json").write_text(json.dumps(hashes, indent=2) + "\n", encoding="utf-8")
    print(summary)


if __name__ == "__main__":
    main()
