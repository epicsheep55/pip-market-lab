"""Verify the lead release and isolate the largest fresh gain. No price reselection."""
from collections import defaultdict
import sys
from pricing import HERE, LEAD, MODES, COSTS, must, rows, digest, load
from cuts import blob, retain, economics


def selected(path):
    return [r for r in rows(path) if not r["excluded"] and r["haircut"] == "0"]


def key(r):
    return r["window"], r["cost"], r["mode"]


def monetary(s):
    return {k: int(v) for k, v in s.items() if k in
            ("stake", "fixed", "credit", "proportional", "net", "gross")}


def check():
    receipt = load(HERE / "Receipt.json")
    must(digest(HERE / "Code.json") == receipt["code"], "independent code")
    for name, expected in receipt["sha256"].items():
        must(digest(HERE / name) == expected, name)
    seal = load(LEAD / "Results.json")["sealed"]
    for name in ("Sales", "Accounts", "Declined"):
        must(digest(LEAD / (name + ".csv")) == seal["files"][name]["sha256"], "lead " + name)
    attribution = load(LEAD / "Attribution.json")["sealed"]
    must(digest(LEAD / "Results.json") == attribution["inputs"], "attribution sources")
    must(digest(LEAD / "Effects.csv") == attribution["comparison"]["sha256"], "effects")

    cases = load(HERE / "Cases.json")
    summary = {(c["window"], c["cost"], m): v for c in cases for m, v in c["summaries"].items()}
    accounts = selected(LEAD / "Accounts.csv")
    must(len(accounts) == len(summary) == 12 and {key(r) for r in accounts} == set(summary), "account keys")
    for a in accounts:
        s = summary[key(a)]
        expected = {"final": s["final"], "rejected": s["refused"], "denied_days": s["denied_days"],
                    "missing": 0, "credited": s["total"]["credit"], "outlay": s["total"]["debit"],
                    "variable_drag": s["total"]["proportional"], "below62": s["total"]["below_62"],
                    "wins": s["total"]["positive"], "buy_below": s["total"]["sales"],
                    "sale_below": sum(b["raw_sales_below"] for b in s["limits"].values()),
                    **{f: s["total"][f] for f in ("sales", "gross", "fixed", "net")}}
        must(all(int(a[k]) == v for k, v in expected.items()), "summary " + repr(key(a)))
    independent = list(rows(HERE / "ConditionalSales.csv"))
    sales = {(*key(s), s["sequence"]): s for s in independent}
    must(len(sales) == len(independent), "unique primary keys")
    fresh = defaultdict(list)
    for r in selected(LEAD / "Sales.csv"):
        s = sales.pop((*key(r), r["sequence"]))
        must(all(s[k] == r[k] for k in s.keys() & r.keys()), "sale identity")
        must(s["minimum"] == r["floor"], "minimum")
        must(int(r["stake"]) + int(r["fixed"]) <= min(820_000, int(r["entry_free"]),
             int(r["entry_settled"]) // 10), "admission")
        if s["phase"] == "fresh":
            must(key(s)[:2] == ("later", "stress"), "unexpected cut")
            fresh[s["mode"]].append(s)
    must(not sales, "missing sales")
    refused = list(rows(HERE / "Refusals.csv"))
    for r, s in zip(selected(LEAD / "Declined.csv"), refused, strict=True):
        must(all(s[k] == r[k] for k in s), "rejected lot")
        required = (620_000 if s["mode"] == "Fixed62" else 420_000) + 2 * COSTS[s["cost"]][1]
        available = min(820_000, int(s["limit"]), int(s["free"]))
        must(required > available and int(r["short"]) == required - available and
             int(r["positions"]) == 0, "refusal funding")
    pair_count = 0
    for e in rows(LEAD / "Effects.csv"):
        if e["family"] != "size" or e["from_haircut"] != "0" or e["to_haircut"] != "0":
            continue
        left, right = (summary[e["window"], e[p + "_cost"], e[p + "_mode"]] for p in ("to", "from"))
        must(int(e["delta_net"]) == left["final"] - right["final"], "pair")
        for field, value in (("gross", "gross"), ("fixed", "fixed"), ("variable", "proportional")):
            must(int(e["delta_" + field]) == left["total"][value] - right["total"][value], field)
        pair_count += 1
    must(pair_count == 12, "size effects")
    comparison = {}
    for m in ("Flexible", "Fixed42"):
        lots = fresh[m]
        winner = max(lots, key=lambda s: int(s["net"]))
        gain = int(winner["net"])
        net = sum(int(s["net"]) for s in lots)
        comparison[m] = dict(largest_fresh=winner, net_fresh=net, net_fresh_less_largest=net - gain,
                             entire_account_less_largest=summary["later", "stress", m]["final"] - gain)
    flex, fixed = comparison["Flexible"], comparison["Fixed42"]
    must(all(flex["largest_fresh"][k] == fixed["largest_fresh"][k]
             for k in ("ticker", "entry", "exit", "reason")), "unmatched largest gain")
    comparison["same_sale_removed_gap"] = flex["entire_account_less_largest"] - fixed["entire_account_less_largest"]
    split = {k: [s for s in fresh["Flexible"] if (int(s["stake"]) == 620_000) == (k == "full")]
             for k in ("smaller", "full")}
    resumed = min(r["entry"] for r in split["full"])
    must(max(r["entry"] for r in split["smaller"]) < resumed, "size sequence")
    groups = {k: economics(monetary(r) for r in lots) for k, lots in split.items()}
    groups["resumed"] = resumed
    groups["prior_lots_open_beyond_resumption"] = sorted(r["ticker"] for r in split["smaller"]
                                                          if r["exit"] > resumed)
    omission = {r["mode"]: dict(final=int(r["final"]), sales=int(r["sales"]), refused=int(r["rejected"]))
                for r in rows(LEAD / "Accounts.csv") if r["window"] == "later" and r["cost"] == "stress"
                and r["excluded"] == "DOGE" and r["haircut"] == "0"}
    must(set(omission) == set(MODES), "omission")
    result = dict(unit="microdollars", original_accounts=len(accounts), matched_sales=len(independent),
                  matched_denials=len(refused), matched_size_pairs=pair_count, after_cut=comparison,
                  entry_sizes=groups, separate_reranked_omission_from_lead=omission,
                  sha256={n: digest(HERE / n) for n in ("verify.py", "Postscore.md", "Receipt.json",
                         "../Attribution.json", "../Results.json")})
    retain("Verified.json", blob(result))
    print("Matched", len(accounts), "accounts,", len(independent), "sales,", len(refused),
          "refusals and", pair_count, "size effects.")


if __name__ == "__main__":
    must(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "Python 3.12 -B")
    check()
