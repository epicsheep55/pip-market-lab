"""Re-create both sealed ETF outputs and compare every summary field and monthly mark."""
from decimal import Decimal as D
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
PARENT = HERE.parent
INITIAL = "9854eb6d9767d75122d81c952a3fb6701e21c45598d7493e7758fa95ef27f6d0"
OWN = "50e0871615de9c4efb3c4cb6c1aa0dead446170aabb8e662be91f1970f0de8eb"
PRIMARY = "caf324ad3ffd5b8601f12a90715956f17c679a7b3286c0e284302ed89b1cd43d"
ENGINE = "14f2489cc4b110f4ac3b7c30a5806df08d84c15307b23f5b707340e94b571101"


def need(ok, info):
    if not ok:
        raise AssertionError(info)


def read(path, pin):
    data = path.read_bytes()
    need(sha256(data).hexdigest()==pin, path.name)
    return data


def independent():
    for name, pin in json.loads(read(HERE/"Initial.json", INITIAL)).items():
        read(HERE/name,pin)
    origin = runpy.run_path(str(HERE/"origins.py"))["verify"]()
    ours = json.loads(read(HERE/"Independent.json", OWN))
    code = runpy.run_path(str(HERE/"replay.py"))
    need(code["verify"]()==ours, "independent replay changed")
    return origin, ours, code


def usd(cents, n=2):
    exact = round(F(cents,100)*10**n)
    whole, part = divmod(abs(exact),10**n)
    return ("-" if exact<0 else "") + f"{whole}.{part:0{n}d}"


def key(row):
    return row["start"],row["cost"],row["policy"]


def monthly(row, market, code, actual):
    units = row["adjusted_nanounits"]
    balance = row["before_sale_cents"]
    bp, flat = code["COST"][row["cost"]]
    entry = market[row["start"]][0][1]
    def position(prices):
        return sum((F(n,10**9)*prices[s] for s,n in units.items()),F(0))
    entry_cost = sum(row["entry_cents"].values())-position(entry)
    peak = 800
    for i, (proof, reported) in enumerate(zip(row["monthly"],actual,strict=True)):
        date, value, change = proof
        closing_day, prices = market[date[:7]][-1]
        gross, charges = code["sale"](units,prices,bp,flat)
        mark = position(prices)
        loss = mark-sum(gross.values())
        peak = max(peak,value)
        need(closing_day==date==reported["date"],"timing")
        need(reported["realized"] is (bool(units) and i+1==row["months"]),"realization")
        need(abs(F(reported["drawdown"])-F(peak-value,peak)) < F(1,10**58), "drawdown")
        fields = {"liquidation":value,"change":change,"mark":balance+mark,"exit_fees":sum(charges.values()),
            "cat":charges["cat"],"sec":charges["sec"],"commission":charges["ticket"],
            "sale_principal":sum(gross.values()),"exit_spread_and_rounding":loss}
        need(set(reported)==set(fields)|{"date","realized","drawdown"},"monthly schema")
        for label, cents in fields.items():
            need(F(reported[label])*100==cents,(key(row),date,label))
    return balance+mark, entry_cost+loss


def expected(row, mark, friction):
    start,cost,policy = key(row)
    exit_fee = sum(row["exit_fees_cents"].values())
    gross = sum(row["sales_by_fund_cents"].values())
    first = row["first12_cents"]
    later = row["later_change_cents"]
    n = row["months"]
    return {"start":start,"cost":cost,"policy":policy,"budget_usd":8,"months":n,
        "status":"hypothetical_sales" if row["simulated_buys"] else ("idle" if policy=="Cash" else "no_purchase"),
        "scheduled_entry":row["entry_day"],"through":row["monthly"][-1][0],"first_year_end":row["monthly"][11][0],
        "simulated_buys":row["simulated_buys"],"simulated_sales":row["simulated_sales"],
        "below_minimum":row["skipped"],"insufficient":row["insufficient"],"skipped_fills":0,
        "unresolved":row["missing"],"notional_usd":usd(sum(row["entry_cents"].values())),
        "entry_fees_usd":usd(sum(row["entry_fees_cents"].values())),"idle_before_sale_usd":usd(row["before_sale_cents"]),
        "first12_liquidation_usd":usd(first),"first12_net_usd":usd(first-800),"later_net_usd":usd(later),
        "later_monthly_net_usd":usd(F(later,n-12),4),"mark_before_exit_usd":usd(mark,6),
        "gross_sale_usd":usd(gross),"exit_fees_usd":usd(exit_fee),"sale_net_usd":usd(gross-exit_fee),
        "fees_usd":usd(row["total_fees_cents"]),"adverse_prices_and_rounding_usd":usd(friction,6),
        "terminal_usd":usd(row["terminal_cents"]),"net_usd":usd(row["net_cents"]),
        "monthly_net_usd":usd(F(row["net_cents"],n),4),"drawdown_pct":usd(F(row["drawdown_fraction"])*10000,6),
        "worst_month":row["worst_month"],"worst_change_usd":usd(row["worst_change_cents"]),
        "losing_months":row["losses"],"withdrawals_usd":"0.00"}


def ticket_boundary(engine):
    # Artificial zero spread isolates the model's terminal threshold. Both outcomes
    # have more than $2 in aggregate sale receipts, but one has a sub-dollar leg.
    qty = {"SPY":D(".1"), "IWM":D(".1")}
    d = "synthetic"
    def exit_at(spy):
        return engine["sale"]({d:{"SPY":D(spy),"IWM":D("10.90")}},d,qty,D(0),D(0),D(0),final=True)
    try:
        exit_at("9.99999999")
    except engine["Unpriced"]:
        pass
    else:
        raise AssertionError("combined proceeds hidden sub-dollar leg")
    exact = exit_at("10")
    need(exact["sale_principal"]==D("2.09") and exact["liquidation"]==D("2.07"),"equal threshold")
    return {"synthetic_only":True,"combined_cents_refused":208,"smaller_leg_cents":99,
            "combined_cents_accepted":209,"net_cents_accepted":207}


def verify():
    sources, saved, code = independent()
    market = code["rates"]()
    primary = json.loads(read(PARENT/"Result.json",PRIMARY))
    read(PARENT/"simulate.py",ENGINE)
    engine = runpy.run_path(str(PARENT/"simulate.py"))
    fresh, trace = engine["build"]()
    need(fresh==primary and primary["research_only"] is True and primary["orders"]==0, "primary drift")
    observed = {key(row):row for row in primary["cases"]}
    need(len(observed)==len(primary["cases"])==len(saved["cases"])==36,"case size")
    need(observed.keys()==trace.keys()=={key(r) for r in saved["cases"]},"membership")
    count = 0
    for row in saved["cases"]:
        label = key(row)
        mark,friction = monthly(row,market,code,trace[label])
        reference = expected(row,mark,friction)
        need(reference==observed[label], (label, {k for k,v in reference.items() if observed[label].get(k)!=v}))
        count += len(trace[label])
    comparisons = []
    for r in saved["comparisons"]:
        delta = r["pair_minus_cents"]
        comparisons.append({"start":r["start"],"cost":r["cost"],"vs_spy_usd":usd(delta["SPY"]),
            "vs_iwm_usd":usd(delta["IWM"]),"vs_cash_usd":usd(delta["Cash"]),
            "less_drawdown":r["lower_drawdown"], "passed":r["passed"]})
    need(comparisons==primary["tests"] and primary["all_passed"] is False,"test changes")
    need(count==1944 and all(r["pair_minus_cents"]["SPY"]<0 and r["pair_minus_cents"]["Cash"]>0
        and not r["lower_drawdown"] and not r["passed"] for r in saved["comparisons"]), "disproof changed")
    for start, field in (("2020-01","long_sessions"),("2024-01","short_sessions")):
        need(sum(len(rows) for m,rows in market.items() if m>=start)==primary["coverage"][field],"window length")
    totals = {k:sum(r[k] for r in saved["cases"]) for k in
              ("simulated_buys","simulated_sales","skipped","missing","insufficient")}
    need(totals==dict(simulated_buys=24, simulated_sales=24, skipped=24, missing=0, insufficient=0),"aggregate")
    return {"research_only":True, "orders":0, "independent_sha256":OWN, "cases":len(observed),
            "monthly_records":count, "comparisons":len(comparisons), "discrepancies":0,
            "case_totals":totals,"pair_passed":sum(r["passed"] for r in comparisons),
            "limits":sources, "threshold":ticket_boundary(engine)}


if __name__ == "__main__":
    print(json.dumps(verify(),sort_keys=True))
