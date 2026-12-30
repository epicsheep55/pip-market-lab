"""Verify both Monday upper bounds by inspection of disjoint groups and both feasible witnesses."""

import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path


HERE = Path(__file__).resolve().parent


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(filename):
    return hashlib.sha256((HERE / filename).read_bytes()).hexdigest()


def rows(filename):
    with (HERE / filename).open(encoding="utf-8") as f:
        yield from csv.DictReader(f)


def action(r):
    return r["window"], r["entry"], r["ticker"]


def check():
    sources = {
        "../Cover.json": "f546adf783b7bca1dc431e40339f852e2b4e2f0c84d861c71d73794d63889165",
        "../Results.json": "607997973639b95e4142691e9f3079e4a2924259974889fec773c2cdaa016083",
        "Results.json": "7499e73097f4d091a59758d0c08b1e7516378a4be369ea4f7efd42fd9a6f548b",
    }
    for file, digest in sources.items():
        require(sha(file) == digest, file)
    cover = json.loads((HERE.parent / "Cover.json").read_bytes())
    for file, digest in cover["files"].items():
        require(sha("../" + file) == digest, file)
    sale_inputs = json.loads((HERE.parent / "Results.json").read_bytes())["files"]
    require(sha("../Opportunities.csv") == sale_inputs["Opportunities.csv"], "opportunities")
    local = json.loads((HERE / "Results.json").read_bytes())["summary"]["sha256"]
    for f in ("Witness.csv", "Capacity.csv", "Reviews.csv"):
        require(sha(f) == local[f], f)
    candidates = {}
    for r in rows("../Opportunities.csv"):
        require(action(r) not in candidates, "duplicate opportunity")
        candidates[action(r)] = r
    registered = {(r["window"], r["date"], t) for r in rows("Reviews.csv")
                  if r["mode"] == "Steady" and r["weekday"] == "0" and r["cost"] == "standard"
                  and not r["excluded"] and int(r["breadth"]) >= 6 for t in r["top3"].split()}
    require(candidates.keys() == registered, "all eligible slots under the original signal")
    independent = {(r["window"], r["buy"], r["coin"]) for r in rows("Witness.csv")}
    exact = {r["window"]: int(r["ceiling"]) for r in rows("Capacity.csv")}
    chosen = {k for k, v in candidates.items() if int(v["selected"])}
    group, members = {}, defaultdict(list)
    for r in rows("../CoverGroups.csv"):
        k = (r["window"], r["group"])
        require(k not in group, "duplicate group")
        group[k] = r
    visited = set()
    cooldown_days = Counter()
    for r in rows("../Coverage.csv"):
        t = action(r)
        require(t not in visited and t in candidates, "repeated or unknown ticket")
        visited.add(t)
        a = candidates[t]
        k = r["window"], r["group"]
        g = group[k]
        require(all(g[field] == r[field] for field in ("cut", "capacity", "symbol")), "group mismatch")
        require((a["exit"], a["reason"]) == (r["exit"], r["reason"]), "different end")
        last = date.fromisoformat(a["exit"]) - timedelta(days=int(a["reason"] in {"trend", "gap", "rank"}))
        require(r["exposure_through"] == str(last), "wrong intraday ordering")
        require(r["entry"] <= g["cut"], "position after cut")
        if g["capacity"] == "1":
            require(g["symbol"] == a["ticker"] and g["cut"] <= a["exit"], "single-name cut")
            cooldown_days[k[0]] += int(g["cut"] > str(last))
        else:
            require(g["capacity"] == "3" and g["symbol"] == "*" and g["cut"] <= str(last),
                    "three-position cut")
        require(int(r["chosen_lead"]) == int(t in chosen), "lead witness label")
        require(int(r["chosen_reviewer"]) == int(t in independent), "independent witness label")
        members[k].append(t)
    require(visited == registered and group.keys() == members.keys(), "cover completeness")
    capacities = defaultdict(Counter)
    for k, actions in members.items():
        rec = group[k]
        cap = int(rec["capacity"])
        require(int(rec["candidates"]) == len(actions), "candidate count")
        require(min(t[1] for t in actions) == rec["earliest_entry"], "first start")
        require(max(candidates[t]["exit"] for t in actions) == rec["last_exit"], "last sale")
        for field, schedule in (("chosen_lead", chosen), ("chosen_reviewer", independent)):
            require(int(rec[field]) == len(set(actions) & schedule) == cap, "witness saturation")
        capacities[k[0]][cap] += 1
    report = {}
    for window, parts in capacities.items():
        limit = parts[1] + 3 * parts[3]
        target = {t for t in candidates if t[0] == window}
        require(limit == exact[window] == len(independent & target) == len(chosen & target),
                "lower bound differs from upper bound")
        report[window] = dict(disjoint_tickets=len(target), capacity_one=parts[1], capacity_three=parts[3],
                              upper=limit, independent_schedule=len(independent & target),
                              lead_schedule=len(chosen & target),
                              tickets_relying_on_same_day_ban=cooldown_days[window])
    return dict(checker=sha("cover_check.py"), receipts=sources, verified=report)


if __name__ == "__main__":
    require(sys.version_info[:2] == (3, 12), "Python 3.12 required")
    mode = sys.argv[1] if len(sys.argv) > 1 else "check"
    require(mode in ("save", "check"), "use save or check")
    result = check()
    if mode == "save":
        with (HERE / "CoverCheck.json").open("x", encoding="utf-8", newline="\n") as f:
            json.dump(result, f, indent=2)
            f.write("\n")
    require(json.loads((HERE / "CoverCheck.json").read_bytes()) == result, "receipt")
    print(result["verified"])
