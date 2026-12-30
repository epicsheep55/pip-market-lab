"""Independent exact checks for PIP-284 BoundsPlan, from dated input rows only."""
import csv
import hashlib
import json
import sys
from fractions import Fraction as F
from itertools import accumulate, combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent
PRINCIPAL = F(40000)
CHECK = F(4000)
FUNDS = ("MSTY", "NVDY", "YMAX", "SPYI")
ASSETS = FUNDS + ("cash",)
MONTHS = [f"2025-{i:02d}" for i in range(1, 13)] + [f"2026-{i:02d}" for i in range(1, 5)]
HASHES = {}


def read(filename):
    path = SOURCE / filename
    HASHES[filename] = hashlib.sha256(path.read_bytes()).hexdigest()
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def fixed():
    marks = {}
    for row in read("Marks.csv"):
        key = row["symbol"], row["date"]
        if key[0] in FUNDS and key[1] in ("2024-12-31", "2025-03-31", "2025-12-31"):
            assert key not in marks
            marks[key] = F(row["mark"])
            assert abs(marks[key]*F(row["units"])-F(row["position_usd"])) <= F(1,2)
    assert len(marks) == 12
    events = {s:{} for s in FUNDS}
    for row in read("cash/payments.csv") + read("control/payments.csv"):
        ex, rec, due = row["ex"], row["record"], row["pay"]
        if not ("2024-12-31" < ex < "2026-05-01"):
            continue
        s = row["ticker"]
        ratio = F(1, 5) if s == "MSTY" and ex >= "2025-12-08" else F(1)
        assert ex <= rec <= due and ex not in events[s]
        events[s][ex] = due[:7], F(row["amount"]) * ratio
    paths = {}
    for s in FUNDS:
        price = marks[s, "2024-12-31"]
        q = PRINCIPAL / price
        receipts, earned = [], []
        for m in MONTHS:
            receipts.append(sum((p for a,p in events[s].values() if a <= m), F(0)))
            earned.append(sum((p for ex,(_,p) in events[s].items() if ex[:7] <= m), F(0)))
        unpaid = [e-p for p,e in zip(receipts,earned)]
        assert min(unpaid) >= 0
        if s == "MSTY":
            assert receipts[11]-receipts[10] == F("0.57068")
        assert (unpaid[11] > 0) == (s == "YMAX")
        assert (unpaid[15] > 0) == (s in ("MSTY","NVDY"))
        march_price = marks[s, "2025-03-31"]
        dec_price = marks[s, "2025-12-31"] / (5 if s == "MSTY" else 1)
        paths[s] = dict(price=price, units=q, march_price=march_price,
            march_earned_per_entry_share=earned[2], march_wealth=q*(march_price+earned[2]),
            dec_price_per_entry_share=dec_price, dec_wealth_cash=q*(dec_price+receipts[11]),
            dec_wealth_claims=q*(dec_price+earned[11]),
            cum_receipts=[p*q for p in receipts], claims=[p*q for p in unpaid],
            payouts_per_entry_share=receipts, claims_per_entry_share=unpaid)
        assert paths[s]["march_wealth"] < PRINCIPAL
    return paths


def two_support(matrix, maximize):
    """Find a two-component witness. The transpose supplies a separate bound.

    Each column is a vertex. Along an edge each row is affine. The minimum
    of these rows is piecewise affine and its maximum lies on a crossing
    or endpoint. For the transpose reverse the two operations. We require
    equality of the resulting lower and upper bounds, without assuming a
    general restriction on the number of nonzero portfolio weights.
    """
    ncols = len(matrix[0])
    choices = []
    for j,k in combinations(range(ncols),2):
        offsets = [v[k] for v in matrix]
        slopes = [v[j]-v[k] for v in matrix]
        points = {F(0), F(1)}
        for a,b in combinations(range(len(matrix)),2):
            if slopes[a] != slopes[b]:
                t = (offsets[b]-offsets[a])/(slopes[a]-slopes[b])
                if 0 < t < 1:
                    points.add(t)
        for t in sorted(points):
            scores = [o+t*d for o,d in zip(offsets, slopes)]
            value = (min if maximize else max)(scores)
            weights = [F(0) for _ in range(ncols)]
            weights[j],weights[k] = t, 1-t
            choices.append((value, weights, scores))
    return (max if maximize else min)(choices, key=lambda x:x[0])


def level_pay(paths, with_claims):
    annual = "dec_wealth_claims" if with_claims else "dec_wealth_cash"
    rows = [[paths[s]["cum_receipts"][i]/(i+1) for s in FUNDS]+[F(0)] for i in range(12)]
    rows.append([(paths[s][annual]-PRINCIPAL)/12 for s in FUNDS]+[F(0)])
    labels = MONTHS[:12]+["annual"]
    low,allocation,constraints = two_support(rows, True)
    high,certificate,cap = two_support(list(zip(*rows)), False)
    assert low == high and 0 < low < CHECK
    assert sum(allocation) == sum(certificate) == 1
    assert min(allocation) >= 0 and min(certificate) >= 0
    assert all(x >= low for x in constraints)
    assert all(x <= high for x in cap)
    surplus = [(x-low)*(i+1) for i,x in enumerate(constraints[:12])]
    annual_after = PRINCIPAL + (constraints[-1]-low)*12
    assert min(surplus) >= 0 and annual_after >= PRINCIPAL
    return dict(ceiling=high, exact_ceiling=str(high),
                feasible_weights=dict(zip(ASSETS,allocation)),
                exact_feasible_weights=dict(zip(ASSETS,map(str,allocation))),
                proof_weights=dict(zip(labels,certificate)),
                exact_proof_weights=dict(zip(labels,map(str,certificate))),
                per_asset_upper_bound=dict(zip(ASSETS,cap)),
                active_constraints=[m for m,r in zip(labels,constraints) if r == low],
                constraints_by_asset=dict(zip(labels,rows)),
                reserve_after_withdrawals=surplus, year_end_after=annual_after)


def factors():
    levels = read("Growth.csv")
    base = {s:{} for s in FUNDS}
    upper = {s:{} for s in FUNDS}
    for r0,r1 in zip(levels,levels[1:]):
        m = r1["month"]
        if m not in MONTHS:
            continue
        assert r0["month"] == (["2024-12"]+MONTHS)[MONTHS.index(m)]
        for s in FUNDS[:3]:
            old, new = int(r0[s]), int(r1[s])
            base[s][m] = F(new,old)
            upper[s][m] = F(2*new+1,2*old-1)
    for r in read("filings/returns.csv")+read("control/returns.csv"):
        s,m = r["ticker"],r["date"][:7]
        assert m in MONTHS and m not in base[s]
        assert len(r["total_return_pct"].split(".")[-1]) == 2
        base[s][m] = 1 + F(r["total_return_pct"])/100
        upper[s][m] = base[s][m] + F(1,20000)
    for s in FUNDS:
        assert set(base[s]) == set(upper[s]) == set(MONTHS)
        assert all(upper[s][m]>base[s][m]>0 for m in MONTHS)
    stress = {s:{m:base[s][m]+F(1,200) for m in MONTHS} for s in FUNDS}
    return dict(displayed=base, rounding_ceiling=upper, half_point=stress)


def hindsight(values):
    # Discount obligations into the units of the best attainable monthly chain.
    # Each full check costs CHECK/G_k original dollars. A miss exhausts all units.
    rates = [{s:values[s][m] for s in FUNDS} | {"cash": F(1)} for m in MONTHS]
    factors = [max(row.values()) for row in rates]
    levels = list(accumulate(factors, lambda x,y:x*y))
    pv = list(accumulate(1/g for g in levels))
    rows = []
    for i,m in enumerate(MONTHS):
        g = levels[i]
        pv_prior = pv[i-1] if i else F(0)
        start = max(F(0), PRINCIPAL-CHECK*pv_prior)
        end = max(F(0), PRINCIPAL-CHECK*pv[i])
        paid = (start-end)*g
        winner = [s for s,v in rates[i].items() if v == factors[i]]
        assert 0 <= paid <= CHECK and end*g == start*g-paid
        assert len(winner) == 1
        rows.append(dict(month=m, winner=winner[0], factor=factors[i], rates=rates[i],
            no_draw=PRINCIPAL*g, prior_to_draw=start*g, paid=paid, after_draw=end*g,
            max_flat_draw_end_floor=PRINCIPAL*(1-1/g)/pv[i],
            max_flat_draw_if_exhausted=PRINCIPAL/pv[i]))
    totals = {}
    for n in (12,16):
        period = rows[:n]
        first_miss = next((r["month"] for r in period if r["paid"] < CHECK), None)
        floor_loss = next((r["month"] for r in period if r["after_draw"] < PRINCIPAL), None)
        every_close = min(period, key=lambda r:r["max_flat_draw_end_floor"])
        totals[n] = dict(no_draw=period[-1]["no_draw"], paid=sum(r["paid"] for r in period),
            after_draw=period[-1]["after_draw"], first_miss=first_miss,
            first_loss_of_capital=floor_loss, full=sum(r["paid"] == CHECK for r in period),
            max_flat_draw_every_close=every_close["max_flat_draw_end_floor"],
            binding_close=every_close["month"], end_floor_only=period[-1]["max_flat_draw_end_floor"],
            no_capital_requirement=period[-1]["max_flat_draw_if_exhausted"])
    return dict(months=rows, totals=totals)


def run():
    assert sys.version_info[:2] == (3,12)
    cash_paths = fixed()
    annual = {"exclude":level_pay(cash_paths,False),"include":level_pay(cash_paths,True)}
    switch = {name:hindsight(data) for name,data in factors().items()}
    return dict(input_hashes=HASHES, fixed=cash_paths, level=annual, switching=switch)


if __name__ == "__main__":
    results = run()
    output = json.dumps(results,indent=2,default=lambda x: round(float(x),12))+"\n"
    (HERE/"BoundProof.json").write_text(output,encoding="utf-8")
    for s, path in results["fixed"].items():
        print(s, path["march_wealth"], float(path["march_wealth"]))
    for name, case in results["level"].items():
        print(name,case["exact_ceiling"],float(case["ceiling"]),case["exact_feasible_weights"],
              {k:v for k,v in case["exact_proof_weights"].items() if v!="0"})
    for name, case in json.loads(output)["switching"].items():
        print(name,case["totals"])
