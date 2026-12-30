"""Cross-check the post-result breakdown and ticket counts against the immutable independent ledger."""
import itertools
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rebuild
from rebuild import HOME, CHARGES, check, decide, encode, load, plans, run, save, sha
from match import BASE, NEW, rows, verify


def tickets(prices, calendar, allocations, mode, charge, monthly):
    # Independent sparse dollar roll, skipping intermediate marks but reconciling every month-end.
    fixed, rate = CHARGES[charge]
    stats = dict(small_buys=0,small_sales=0,unfunded=0,scaled=0)
    cash, holdings, last, wait = 40000., {}, {}, False
    for block in calendar:
        prices0 = prices[block[0]]
        weights = allocations[int(block[0][:4])]
        here = {s:v*prices0[s]/last[s] for s,v in holdings.items()}
        value = cash+sum(here.values())
        for s in list(here):
            goal = weights.get(s,0.)*value
            cut = here[s]-goal
            if goal and cut < 25:
                if cut > 1e-6:
                    stats["small_sales"] += 1
                continue
            cash += cut*(1-rate)-fixed
            wait = True
            if goal:
                here[s] = goal
            else:
                del here[s]
        entry = prices[block[3 if wait else 0]]
        at_entry = {s:v*entry[s]/prices0[s] for s,v in here.items()}
        value = cash+sum(at_entry.values())
        demand = {s:value*w-at_entry.get(s,0.) for s,w in weights.items()}
        stats["small_buys"] += sum(1e-6 < q < 25. for q in demand.values())
        buy = {s:q for s,q in demand.items() if q >= 25.}
        if buy:
            spendable = cash - fixed*len(buy)
            gross = (1+rate)*sum(buy.values())
            if spendable <= 0:
                stats["unfunded"] += len(buy)
            else:
                if gross-spendable > 1e-6:
                    stats["scaled"] += len(buy)
                factor=min(spendable/gross,1.)
                for s,q in buy.items():
                    at_entry[s] = at_entry.get(s,0.) + factor*q
                cash=max(0.,spendable-factor*gross)
        last = prices[block[-1]]
        holdings={s:v*last[s]/entry[s] for s,v in at_entry.items()}
        close=cash+sum(holdings.values())*(1-rate)-len(holdings)*fixed
        wait = mode == "pay" and bool(holdings)
        if wait:
            cash = close - min(400000, math.floor(max(0.,close-40000.)*100))/100
            holdings = {}
            close = cash
        check(abs(close-monthly[block[0][:7]])<1e-5, "sparse closing mismatch")
    return stats


def main():
    own = json.loads((HOME/"Attribution.json").read_bytes())
    published = json.loads((BASE/"Breakdown.json").read_bytes())
    check(own["lead"] == verify(BASE, False) == published["source"]["receipt"], "primary source differs")
    check(own["plan"] == published["source"]["plan_sha256"] and
          sha(HOME.parent/"breakdown.py") == published["code"], "supplement changed")
    differences = []
    def near(a,b):
        differences.append(abs(a-b))
        check(differences[-1]<1e-5, "breakdown disagreement")
    def signature(r):
        return r["strategy"],r["cost"],r["year"]
    theirs = {signature(r):r for r in published["annual"]}
    effects = 0
    for item in own["contributions"]:
        ref = theirs.pop(signature(item))
        for field in ("opening","closing","fees","net"):
            near(item[field],ref[field])
        near(item["prior_exit_reserve"]-item["exit_reserve"],ref["released_exit_reserve"])
        check(item["effects"].keys() == ref["gross_effects"].keys(),"missing attribution")
        for ticker, v in item["effects"].items():
            effects += 1
            near(v,ref["gross_effects"][ticker])
    check(not theirs,"missing years")
    monthly=rows(HOME/"Months.csv")
    closing = {(r["strategy"],r["cost"],r["mode"],r["month"]):float(r["closing"]) for r in monthly}
    for level, gap in published["gaps"].items():
        spread = {m:x-closing["eight",l,o,m] for (s,l,o,m),x in closing.items()
                  if s=="wide" and l==level and o=="retain"}
        check([m for m,v in spread.items() if v>0] == gap["wide_led_at_month_end"],"ahead dates")
        near(spread["2025-12"],gap["dec_2025"])
        near(spread["2026-06"],gap["jun_2026"])
        near(spread["2026-06"]-spread["2025-12"], gap["last_six"])
    for n,value in published["eight_ex_nvda"].items():
        account, = [r for r in rows(HOME/"Accounts.csv") if r["strategy"]=="prior_no_nvda" and
                    r["mode"]=="retain" and r["cost"]=="standard" and r["months"]==n]
        near(value,float(account["cash"]))
    pay = [r for r in monthly if r["strategy"]=="wide" and r["cost"]=="standard" and r["mode"]=="pay"]
    check(max([float(r["paid"]),r["month"]] for r in pay)==published["max_paid"],"highest")
    check(sum(float(r["paid"])>0 for r in pay) == published["positive_payouts"],"paid months")
    for a,b in zip(own["pay_gains_at_least_4000"],published["payout_under_goal_despite_gain"],strict=True):
        check(a["month"] == b["month"] and all(a[k] == round(b[k],2) for k in ["opening","net","paid"]), "payment detail")
    check(own["random"]["cb_2016"] == published["cb_first_year_draws"] and
          own["random"]["cb_2016_above_wide"] == published["cb_first_year_above_wide"],"CB count")
    prices, universe, _ = load()
    _, weights = plans(prices,universe)
    ds = [d for d in prices if "2016-01" <= d < "2026-07"]
    groups = [list(g) for _,g in itertools.groupby(ds,key=lambda d:d[:7])]
    records = rows(BASE/"Tickets.csv")
    for record in records:
        strategy, level, mode = record["strategy"],record["cost"],record["mode"]
        values = {m:v for (s,c,t,m),v in closing.items() if (s,c,t)==(strategy,level,mode)}
        check(len(values)==126 and strategy in NEW,"ticket months")
        counts = tickets(prices,groups,weights[strategy],mode,level,values)
        check(all(counts[k]==int(record[k]) for k in counts), "sizing mismatch")
    check(len(records)==48,"ticket coverage")
    try:
        rebuild.CAPITAL = 8.
        small = run(groups,prices,"wide",weights["wide"],"standard","retain")[0]
    finally:
        rebuild.CAPITAL = 40000.
    check(small["cash"]==published["checks"]["small_cash"]==8. and
          small["buys"]==published["checks"]["small_purchases"]==0,"small")
    name=weights["wide"][2016]
    old = decide(prices,universe,2016)
    s=old["top"]
    inner=published["checks"]["removed_interior_date"]
    future=published["checks"]["removed_future_date"]
    check(s in name and old["base"] < inner < old["through"] < future,"gap timing")
    changed = dict(prices)
    changed[inner]=dict(prices[inner])
    del changed[inner][s]
    check(s in decide(changed,universe,2016)["missing"].split(),"history gap")
    changed=dict(prices)
    changed[future]=dict(prices[future])
    del changed[future][s]
    check(decide(changed,universe,2016)==old,"future leaked")
    try:
        run(groups,changed,"wide",weights["wide"],"standard","retain")
    except KeyError as e:
        check(e.args==(s,),"unexpected future failure")
    else:
        raise AssertionError("future gap ignored")
    result=dict(lead=sha(BASE/"Breakdown.json"), reviewer=sha(HOME/"Attribution.json"), code=sha(Path(__file__)),
                years=len(own["contributions"]), ticker_effects=effects, max_amount_error=max(differences),
                ticket_ledgers=len(records), sparse_month_checks=len(records)*126, missing_within_window_excluded=s,
                missing_future_price_stopped_holding=True, future_change_ignored_at_selection=True, small=small,
                mismatches=0)
    print(result,save("Confirmed.json",encode(result)))


if __name__ == "__main__":
    main()
