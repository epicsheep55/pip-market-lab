"""PIP-175 conditional economics around the first 62-cent refusal."""
from collections import Counter
import csv
from datetime import UTC, datetime
from hashlib import sha256
from io import StringIO
import json
import sys
from pricing import (HERE, LEAD, MARKET, MODES, BOUNDS, COSTS, INITIAL, rows, digest, load,
                     must, market, simulate, stress_cases)


def blob(obj):
    return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode("ascii")


def table(data):
    stream = StringIO()
    out = csv.DictWriter(stream, fieldnames=list(data[0]), lineterminator="\n")
    out.writeheader()
    out.writerows(data)
    return stream.getvalue().encode("ascii")


def retain(name, data):
    path = HERE / name
    if sys.argv[1:] == ["--seal"] and not path.exists():
        with path.open("xb") as f:
            f.write(data)
    must(path.read_bytes() == data, name + " mismatch")


def upstream(run, period, cost):
    def selected(records):
        return [r for r in records if (r["window"], r["cost"], r["mode"], r["excluded"]) ==
                (period, cost, "Keep", "")]
    source, = selected(load(MARKET / "Accounts.json"))
    must((run["final"], len(run["sales"]), len(run["refused"])) ==
         (source["final"], source["sales"], source["rejected"]), "Keep cash")
    for file, key in (("Sales.csv", "sales"), ("Declined.csv", "refused")):
        for r, orig in zip(run[key], selected(rows(MARKET / file)), strict=True):
            must(all(str(v) == orig[k] for k, v in r.items() if k in orig), "Keep " + file)


def economics(orders):
    orders = list(orders)
    def total(field):
        return sum(x[field] for x in orders)
    result = dict(sales=len(orders), bought=total("stake"), debit=total("stake") + total("fixed"),
                  credit=total("credit"), gross=total("gross"), proportional=total("proportional"),
                  fixed=total("fixed"), net=total("net"), positive=sum(x["net"] > 0 for x in orders),
                  raw_gainers=sum(x["gross"] > 0 for x in orders),
                  lost_to_charges=sum(x["gross"] > 0 >= x["net"] for x in orders),
                  lost_to_fixed=sum(x["net"] + x["fixed"] > 0 >= x["net"] for x in orders),
                  below_62=sum(x["stake"] < 620_000 for x in orders),
                  net_below_62=sum(x["net"] for x in orders if x["stake"] < 620_000))
    must(result["net"] == result["gross"] - result["proportional"] - result["fixed"] ==
         result["credit"] - result["debit"], "fee identity")
    return result


def disposition(row, cut):
    if not cut:
        return "no_fixed62_refusal"
    if row["entry"] >= cut:
        return "fresh"
    if row["exit"] < cut or (row["exit"] == cut and row["reason"] in ("gap", "rank")):
        return "settled"
    return "pending"


def split_case(run, cut):
    sales, refused = run["sales"], run["refused"]
    amounts = Counter(s["stake"] for s in sales)
    details = dict(total=economics(sales), final=run["final"], refused=len(refused),
                   denied_days=len({r["date"] for r in refused}), first_refused=refused[0] if refused else None,
                   first_fixed62_date=cut, sizes=dict(amounts), at_cut=None, phases=None, fresh=None, by_size={})
    details["limits"] = {}
    for limit in (1_000_000, 5_000_000):
        applicable = [s for s in sales if s["minimum"] == limit]
        details["limits"][f"{limit//1_000_000}_dollars"] = dict(
            lots=len(applicable), buys_below=sum(s["stake"] < limit for s in applicable),
            raw_sales_below=sum(s["stake"] + s["gross"] < limit for s in applicable),
            after_entry_rate_below=sum(s["estimated_notional"] < limit for s in applicable))
    if not cut:
        return details
    anchor = run["cuts"][cut]
    phases = {tag: [s for s in sales if disposition(s, cut) == tag] for tag in ("settled", "pending", "fresh")}
    costs = {tag: economics(orders) for tag, orders in phases.items()}
    fresh = phases["fresh"]
    must(anchor["settled"] == INITIAL + costs["settled"]["net"], "cut basis")
    must(sorted(r["ticker"] for r in phases["pending"]) == anchor["pending"], "pending symbols")
    must(anchor["settled"] == anchor["free"] + costs["pending"]["debit"], "pending funding")
    must(anchor["settled"] + costs["pending"]["net"] + costs["fresh"]["net"] == run["final"],
         "forward P&L")
    must(anchor["free"] + costs["pending"]["credit"] + costs["fresh"]["net"] == run["final"],
         "forward cash")
    details["at_cut"] = anchor
    details["phases"] = costs
    details["fresh"] = dict(orders_on_date=sum(s["entry"] == cut for s in fresh),
                            orders_later=sum(s["entry"] > cut for s in fresh),
                            refused_since=sum(s["date"] >= cut for s in refused),
                            refused_later=sum(s["date"] > cut for s in refused),
                            distinct_refusal_dates_since=len({s["date"] for s in refused if s["date"] >= cut}),
                            min_stake=min((s["stake"] for s in fresh), default=None),
                            max_stake=max((s["stake"] for s in fresh), default=None),
                            first_later_62=min((s["entry"] for s in fresh if s["entry"] > cut and
                                              s["stake"] == 620000), default=None))
    for amount in sorted({s["stake"] for s in fresh}):
        details["by_size"][amount] = economics(s for s in fresh if s["stake"] == amount)
    return details


def matched(left, right, cut):
    def indexed(run):
        eligible = [o for o in run["sales"] if disposition(o, cut) == "fresh"]
        index = {(o["ticker"], o["entry"], o["exit"], o["reason"]): o for o in eligible}
        must(len(eligible) == len(index), "duplicate lot")
        return index
    a, b = indexed(left), indexed(right)
    overlap = a.keys() & b.keys()
    both_a = economics(a[k] for k in overlap)
    both_b = economics(b[k] for k in overlap)
    added = economics(a[k] for k in a.keys() - overlap)
    omitted = economics(b[k] for k in b.keys() - overlap)
    delta = both_a["net"] - both_b["net"] + added["net"] - omitted["net"]
    must(delta == economics(a.values())["net"] - economics(b.values())["net"], "matched net")
    return dict(common_left=both_a, common_right=both_b, only_left=added, only_right=omitted,
                net_difference=delta)


def study():
    px, floors = market()
    output, sale_rows, refusal_rows = [], [], []
    for window in BOUNDS:
        for cost in COSTS:
            paths = {m: simulate(px, floors, window, cost, m) for m in MODES}
            ref = paths["Fixed62"]
            upstream(ref, window, cost)
            cut = ref["refused"][0]["date"] if ref["refused"] else None
            summaries = {m: split_case(paths[m], cut) for m in MODES}
            comparisons = {}
            if cut:
                must(not ref["cuts"][cut]["accepted"], "prior batch purchase")
                for phase in ("settled", "pending"):
                    def subset(path):
                        later = {"cash", "realized", "sequence"} if phase == "pending" else set()
                        return [{k: v for k, v in s.items() if k not in later}
                                for s in path["sales"] if disposition(s, cut) == phase]
                    must(subset(ref) == subset(paths["Flexible"]), "pre-cut discrepancy")
                for a, b in (("Flexible", "Fixed62"), ("Flexible", "Fixed42"), ("Fixed42", "Fixed62")):
                    delta = {k: summaries[a]["phases"][k]["net"] - summaries[b]["phases"][k]["net"]
                             for k in ("settled", "pending", "fresh")}
                    gap = paths[a]["final"] - paths[b]["final"]
                    must(sum(delta.values()) == gap, "difference decomposition")
                    comparisons[f"{a}_minus_{b}"] = dict(net=gap, portions=delta,
                                                      fresh_matching=matched(paths[a], paths[b], cut))
            else:
                must(ref["sales"] == paths["Flexible"]["sales"], "uncut divergence")
            output.append(dict(window=window, cost=cost, cut=cut, summaries=summaries,
                               comparisons=comparisons if cut else None))
            for mode, run in paths.items():
                tags = dict(window=window, cost=cost, mode=mode)
                sale_rows.extend(dict(**tags, phase=disposition(r, cut), **r) for r in run["sales"])
                refusal_rows.extend(dict(**tags, **r) for r in run["refused"])
    return output, sale_rows, refusal_rows


def main():
    must(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "Python 3.12 -B")
    seal = HERE / "Code.json"
    hashes = {name: digest(HERE / name) for name in
              ["pricing.py", "cuts.py", "Freeze.json", "../Plan.md", "../Freeze.json"]}
    if not seal.exists() and sys.argv[1:] == ["--seal"]:
        retain("Code.json", blob(dict(utc=datetime.now(UTC).isoformat(), sha256=hashes)))
    must(load(seal)["sha256"] == hashes, "code hash")
    bounds = stress_cases()
    tests, sales, denied = study()
    files = {"Cases.json": blob(tests), "ConditionalSales.csv": table(sales),
             "Refusals.csv": table(denied), "Boundaries.csv": table(bounds)}
    for file, contents in files.items():
        retain(file, contents)
    receipt = dict(unit="microdollars", tested_accounts=12, sales=len(sales), refused=len(denied),
                   cut_count=sum(t["cut"] is not None for t in tests), boundaries=len(bounds),
                   code=digest(seal), sha256={k: sha256(v).hexdigest() for k, v in files.items()})
    retain("Receipt.json", blob(receipt))
    print(json.dumps(receipt))


if __name__ == "__main__":
    main()
