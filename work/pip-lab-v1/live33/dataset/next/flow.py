"""PIP-468. Track source dependence without dropping trades or repricing."""
from collections import Counter, defaultdict
from decimal import Decimal as D, localcontext
from pathlib import Path
from runpy import run_path
import json


HERE = Path(__file__).resolve().parent
t = run_path(str(HERE / "trace.py"))
read, ident, require = (t[k] for k in ("read", "identity", "require"))
GROUPS = ("different_symbol", "execution_blank", "same_symbol_other_hold", "same_symbol_same_hold")


def ticket(r):
    return (r["execution"],r["micro"],r["decision"],r["symbol"],r["hours"],D(r["cap"]))


def check():
    schedule = {(r["feed"],r["decision"]):(r["symbol"], r["hours"]) for r in read(t["PLAN"])}
    supplement = {(r["feed"],r["symbol"],r["hour"]) for r in read(t["SUPPLEMENT"])}
    uses, sales = t["index"]("Uses.csv"), t["index"]("Sales.csv")
    computed = {ident(r):r for r in read(HERE / "Appointments.csv")}
    require(len(computed) == 372 and all(k[0] == "full" for k in computed), "appointment grid")
    booked = {tuple(r[k] for k in ("window","signal","execution","micro")):r
              for r in read(t["IDEAS"] / "Results.csv") if r["signal"] != r["execution"]}
    dependencies, source_keys = set(), set()
    hit = {}
    for k, r in uses.items():
        term = ticket(r)
        if r["origin"] == "cross_new":
            require(term not in source_keys, "repeated first use")
            source_keys.add(term)
            if int(computed[k]["extension_reads"]):
                dependencies.add(term)
        elif r["origin"] == "cross_repeated":
            require(term in source_keys and k[0] == "restart", "missing parent")
        else:
            require(r["origin"] == "original" and term not in dependencies, "diagonal misattribution")
        hit[k] = term in dependencies

    # Pair fees only after checking that every category and decision is identical.
    grid, accounts, candidates = {}, {}, {}
    groups = defaultdict(Counter)
    money = defaultdict(lambda: defaultdict(lambda:D(0)))
    with localcontext() as ctx:
        ctx.prec = 50
        for r in read(t["IDEAS"] / "Reviews.csv"):
            k = ident(r)
            win, src, venue, fee, date = k
            if not r["symbol"]:
                continue
            d, h = t["utc"](date), int(r["hours"])
            if d + (h + 1)*3600 >= t["END"]:
                continue
            cat = t["category"](k, r, schedule)
            case = src,venue,date,r["symbol"],h
            if case not in candidates:
                candidates[case] = {(venue,r["symbol"],t["stamp"](d + i*3600))
                                    for i in (-1, *range(1,h+2))} & supplement
            possible = bool(candidates[case])
            used = hit.get(k, False)
            done = k in sales
            require(not used or possible, "read outside potential")
            require(done == (r["status"] == "bought"), "recorded sale omitted")
            require((k in uses) == (r["status"] in ("close", "open", "bought")), "status mismatch")
            cell = (cat, possible, used, done, r["status"], uses.get(k, {}).get("origin"))
            key = win,src,venue,date
            if fee == "0":
                require(key not in grid, "duplicate calendar")
                grid[key] = cell
                for group in ("all",cat,src + "_signal"):
                    stats = groups[win,group]
                    stats["timely"] += 1
                    stats["possible"] += possible
                    stats["possible_busy"] += possible and r["status"] == "busy"
                    stats["possible_not_read"] += possible and k in uses and not used
                    stats["needed"] += used
                    stats["refused_when_needed"] += used and not done
                    stats["booked_when_needed"] += used and done
            else:
                require(fee == "200" and grid.pop(key) == cell, "fee-pair mismatch")
            if done:
                account = money[k[:4]]
                row = sales[k]
                net = D(row["net"])
                require(net == D(row["credit"]) - D(row["debit"]), "sale not reconciled")
                account["net"] += net
                account["count"] += 1
                if used:
                    account["extension_net"] += net
                    account["extension_count"] += 1
                    account[cat + "_net"] += net
                    account[cat + "_count"] += 1
        require(not grid and set(money) == set(booked), "unmatched account or fee")
        for key, data in money.items():
            require(data["net"] + D(8) == D(booked[key]["cash"])
                    and data["count"] == D(booked[key]["sales"]), "published account mismatch")
            require(data["extension_net"] == data["different_symbol_net"] + data["execution_blank_net"],
                    "same-coin dependency")
            accounts["|".join(key)] = {k:(int(v) if k.endswith("count") else format(v,"f"))
                                        for k,v in data.items()}
    union = set().union(*candidates.values())
    require(len(union) == 5200 and len(dependencies) == 154 and len(source_keys) == 372,
            "extension population")
    for counts in groups.values():
        require(counts["possible"] == counts["possible_busy"] + counts["possible_not_read"]
                + counts["needed"], "gap not explained")
        require(counts["needed"] == counts["refused_when_needed"] + counts["booked_when_needed"],
                "unclassified dependency")
    require([groups["full", "all"][name] for name in
             ("timely","possible","needed","booked_when_needed")] == [1268,190,77,36],
            "full appointment totals")
    return {"fee_pairs_verified":True,"full_preflight_extension_hours":len(union),
            "source_note":"Restart reuses exact cached dependencies. No new price reads.",
            "nominations_by_window_and_group":{"|".join(k):dict(v) for k,v in groups.items()},
            "booked_usd_by_window_signal_execution_micro":accounts,
            "limit":"These are signed ledger subtotals, not the change in cash if records were unavailable."}


if __name__ == "__main__":
    print(json.dumps(check(),indent=2,sort_keys=True))
