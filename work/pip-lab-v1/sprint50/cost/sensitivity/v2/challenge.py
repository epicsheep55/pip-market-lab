"""Second calculation on the saved outputs, using integer inequalities only."""
import hashlib
import json
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent
RAW = (BASE / "Results.json").read_bytes()
DATA = json.loads(RAW)


def demand(test):
    if not test:
        raise RuntimeError("integer counterexample")


def accepted(n, b):
    # Enumerate near the *loss* as integer raw units, including impossible neighbors.
    guesses = range(n*b//10000-2, n*b//10000+4)
    kept = [n-k for k in guesses if 0 <= k < n and k*10000 <= n*75
            and n*b-10000 < k*10000 < n*b+10000]
    return sorted(kept)


def verify():
    demand(sys.version_info[:2] == (3,12))
    demand(hashlib.sha256(RAW).hexdigest() == "7a8d7366c06749118c49d90fb2e0dca48992682514a221681028f4cdc47e1144")
    demand(DATA["authority"] is False and DATA["qualifying_sales"] == DATA["market_observations"] == 0)
    demand(DATA["out_of_range_refusals"] == ["0.99","1.01"] and DATA["malformed_lot_refusals"] == 5)
    demand(set(DATA["cases"]) == {"400000","500000","600000"})
    lots = cash_edges = nominal_edges = 0
    for label, profile in DATA["cases"].items():
        p = int(label)
        demand(profile["cap_micro_usd"] == (620000 if p == 500000 else 800000))
        demand(profile["reader_floor_excludes"] == (p == 400000))
        for mark, r in (("0.995",995),("1",1000),("1.005",1005)):
            for timing, targets in profile["gross_minimum_targets"][mark].items():
                d = 1000 if timing == "exit_mark_only_after_par_entry" else max(1000,r)
                c = min(1000,r)
                for fee,g in (("reference",20000),("ceiling",3000)):
                    for goal,raw in targets[fee].items():
                        # Both sides in units of 1/100000 of a microdollar.
                        need = (95 if goal == "recover95_no_setup" else 100) * p * d + 200000*g
                        if goal == "restore_one_locked":
                            need += 754475*60*100
                        demand(100*(raw-1)*c < need <= 100*raw*c)
                        cash_edges += 1
        par = profile["gross_minimum_targets"]["1"]["same_mark_both_legs"]
        for method, rows in profile["methods"].items():
            b = {"Order":74, "Build":75}[method]
            demand(rows["reported_bps_both_legs"] == b and len(rows["precision_sweep"]) == 10)
            for d, row in enumerate(rows["precision_sweep"]):
                n = p * 10**d // 1000000
                demand(n == row["nominal_tokens"] and d == row["token_decimals"])
                if not n:
                    demand(row["hold"] == "zero_lot" and "lots" not in row)
                    continue
                qs = accepted(n,b)
                demand(qs == [x["buy_min"] for x in row["lots"]])
                all_exits = []
                for q, x in zip(qs,row["lots"],strict=True):
                    nominal = 1000000*q // 10**d
                    demand(q == x["sold"] and nominal == x["sale_nominal"])
                    exits = accepted(nominal,b)
                    demand([min(exits),max(exits)] == x["sale_min_range"])
                    lots += 1
                    all_exits.extend(exits)
                demand([min(all_exits),max(all_exits)] == row["min_return_range"])
                threshold = row["max_equal_fee_each_for_95_micro_usd"]
                demand(200*threshold <= 100*min(all_exits)-95*p < 200*(threshold+1))
            for fee, targets in rows["par_nominal_sale_targets"].items():
                for goal, edge in targets.items():
                    t = par[fee][goal]
                    for limit, func in (("conservative",min),("best",max)):
                        n = edge[limit]
                        demand(func(accepted(n-1,b)) < t <= func(accepted(n,b)))
                        nominal_edges += 1
    demand((cash_edges,nominal_edges) == (108,60))
    for row in DATA["native_size_checks"]:
        whole, _, digits = row["mark"].partition(".")
        numerator = int(whole+digits)
        scale = 10**len(digits)
        q = row["planned_raw"]
        if row["amount"] == 600000:
            demand(q*numerator <= 600000*scale < (q+1)*numerator)
        else:
            demand((q-1)*min(numerator,scale) < 400000*scale <= q*min(numerator,scale))
        demand((q != row["amount"]) == row["fresh_pair_required"])
    print(f"Checked {lots} lots, {cash_edges} cash edges, {nominal_edges} nominal edges and "
          f"{len(DATA['native_size_checks'])} size checks. No observed sales.")


if __name__ == "__main__":
    verify()
