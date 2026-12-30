"""Check original controls, comparison completeness and strict decision criteria."""
from hashlib import sha256
import json
from rebuild import LAB, HERE, EDGES, bytestring, digest, immutable, need, verify_plan

FROZEN_RESULTS = "0be6d81172318e76e18e661c7e68570b8b66d4d91e7bff23eb3ab960935e817c"


def archive():
    verify_plan()
    f = HERE / "independent.json"
    need(digest(f) == FROZEN_RESULTS)
    b = json.loads(f.read_bytes())
    need(digest(HERE / "rebuild.py") == b["code"])
    return b["runs"]


def check_original(runs):
    matched = rows = 0
    for arm, rule in (("01", "momentum"), ("10", "fixed")):
        source = json.loads((LAB / "run01" / f"arm-{arm}.json").read_bytes())["books"]
        for group in EDGES:
            for record in source[group]["outcomes"]:
                key = "|".join((group, record["phase"], rule, record["scenario"], ""))
                x = runs[key]
                need(record["net"] == x["terminal"] and record["closed_net"] == x["closed"], key)
                need(record["n"] == x["sales"] and record["draw"] == x["draw"], key)
                need(sha256(bytestring(record["trades"])).hexdigest() == x["trades_hash"], key)
                if x["unknown"]:
                    hole = record["unresolved"]
                    need([hole[k] for k in ("decision", "asset", "entry", "unknown", "size")] == x["unknown"])
                else:
                    need(record["unresolved"] is None)
                matched += 1
                rows += x["sales"]
    need(matched == 36)
    return dict(accounts=matched, sale_rows=rows)


def investigate(runs, group, window):
    def path(rule="reset", case="standard", exclude=""):
        return runs["|".join((group, window, rule, case, exclude))]
    new, old, momentum = path(), path("fixed"), path("momentum")
    x, y = new["terminal"], old["terminal"]
    stress, adverse = path(case="stress")["terminal"], path(case="sale15")["terminal"]
    benchmarks = {item["symbol"]: item["net"] for item in new["benchmarks"]}
    first = new.get("hold_first", {}).get("net")
    sol = next(v for k, v in benchmarks.items() if k.startswith("SOLUS"))
    avg = None if None in benchmarks.values() else sum(benchmarks.values()) / len(benchmarks)
    missing_symbol = {sym: path(exclude=sym)["terminal"] for sym in benchmarks}
    no_best = {name: (item["without"] if x is not None else None)
               for name, item in new["concentration"].items()}
    # None, false and true are kept separate. An unknown comparison cannot pass.
    def greater(a, b=0):
        return None if a is None or b is None else a > b
    gates = dict(complete_reset=x is not None, hundred_sales=new["sales"] >= 100,
                 positive=greater(x), beats_SOL=greater(x, sol), positive_stress=greater(stress),
                 without_sale=greater(no_best["sale"]))
    if window in ("full", "matched"):
        gates.update(fewer_sales=None if x is None or y is None else new["sales"] < old["sales"],
                     lower_charges=None if x is None or y is None else new["friction"] < old["friction"],
                     beats_fixed=greater(x, y), beats_momentum=greater(x, momentum["terminal"]),
                     beats_first=greater(x, first), beats_mean=greater(x, avg),
                     positive_sale15=greater(adverse), without_asset=greater(no_best["asset"]),
                     without_month=greater(no_best["month"]))
        for sym, v in missing_symbol.items():
            gates["rerun_without_" + sym] = greater(v)
    savings = gross = delta = None
    if None not in (x, y):
        savings = old["friction"] - new["friction"]
        gross = (x + new["friction"]) - (y + old["friction"])
        delta = x - y
        need(delta == gross + savings)
    return dict(sales=new["sales"], fixed_sales=old["sales"], net=x, fixed_net=y,
                stress=stress, adverse=adverse, omitted=missing_symbol, arithmetic=no_best,
                friction_saved=savings, price_effect_difference=gross, net_difference=delta,
                candidate_first_hold=first, SOL=sol, mean=avg, momentum=momentum["terminal"],
                unknown=new["unknown"], gates=gates, all_true=all(v is True for v in gates.values()),
                failed=[k for k, v in gates.items() if v is False],
                unassessable=[k for k, v in gates.items() if v is None])


if __name__ == "__main__":
    runs = archive()
    control = check_original(runs)
    findings = {g + "|" + w: investigate(runs, g, w) for g in EDGES
                for w in ("full", "matched", "validation", "later")}
    immutable("challenge.json", bytestring(dict(archive=FROZEN_RESULTS, code=digest(HERE / "challenge.py"),
                                              original=control, comparisons=findings)))
    print("Original controls reconciled", control)
