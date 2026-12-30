"""Prepare auditable, aggregate-only reporting; no external requests."""
from collections import Counter
from pathlib import Path
from statistics import median

HERE=Path(__file__).resolve().parent


def key(row):
    return row["rule"],row["period"],row["mode"],row["basis"]


def reconcile(a,b):
    assert a["decisions"]==b["decisions"]
    original = {key(x):x for x in a["runs"]}
    other = {key(x):x for x in b["runs"]}
    assert len(original)==len(other)==500 and original.keys()==other.keys()
    highest = 0
    counts = Counter()
    for k,x in original.items():
        y = other[k]
        assert len(x.get("months",[]))==len(y["months"])
        pairs = [(x,y)]+list(zip(x.get("months",[]),y["months"]))
        counts["months"]+=len(pairs)-1
        for r,s in pairs:
            assert set(r)-{"months"}==set(s)-{"months"}
            for field,v in r.items():
                if field=="months":
                    continue
                if type(v) is float:
                    delta=abs(v-float(s[field]))
                    assert delta < (1e-10 if field=="drawdown" else 1e-5),(k,field,v,s[field])
                    if field!="drawdown":
                        highest=max(highest,delta)
                    counts["numeric"]+=1
                else:
                    assert v==s[field],(k,field,v,s[field])
    assert counts["months"]==2520
    return dict(monthly_decisions=len(a["decisions"]),account_paths=len(original),
                archived_controls=363,new_filter_and_omission_paths=137,
                detailed_months=counts["months"],numeric_checks=counts["numeric"],
                max_usd_difference=f"{highest:.12f}")


def usd(v):
    return format(v,".2f")


def periods(rows):
    worst=min(rows,key=lambda x:x["gain"])
    return dict(start=rows[0]["month"],end=rows[-1]["month"],months=len(rows),
                opening=usd(rows[0]["opening"]),closing=usd(rows[-1]["closing"]),
                gain=usd(sum(r["gain"] for r in rows)),
                average_monthly=usd(sum(r["gain"] for r in rows)/len(rows)),
                lost_months=sum(r["gain"]<0 for r in rows),
                gain_months_at_4000=sum(r["gain"]>=4000 for r in rows),
                worst_month=worst["month"],worst_net=usd(worst["gain"]),
                payments=usd(sum(r["payout"] for r in rows)),
                paid_months=sum(r["payout"]>0 for r in rows),
                full_payments=sum(r["payout"]>=4000 for r in rows))


def account(v):
    return dict(cash=usd(v["cash"]),gain=usd(v["gain"]),payments=usd(v["payout"]),
                drawdown_pct=format(100*v["drawdown"],".4f"),
                turnover=usd(v["turnover"]),fees=usd(v["fees"]),buys=v["buys"],
                sales=v["sales"],full_closures=v["closures"])


def summary(result,agreement):
    r = {key(x):x for x in result["runs"]}
    ids = ["filter","equal","spy","cash"]
    def get(rule,period="full",basis=5,mode="retain"):
        return r[rule,period,mode,basis]
    out={}
    starts=[s["month"] for s in result["decisions"][:115]]
    for code in ids:
        main = get(code)
        m = main["months"]
        assert len(m)==126
        pay = get(code,mode="pay")
        annual = [get(code,t)["cash"] for t in starts]
        assert len(annual)==115
        out[code]=dict(standard=account(main),lower=account(get(code,basis=1)),
            stress=account(get(code,basis=20)),early=account(get(code,"early")),late=account(get(code,"late")),
            retained=periods(m),first_12=periods(m[:12]),remaining_114=periods(m[12:]),
            withdrawals=dict(**account(pay),period=periods(pay["months"])),
            fresh_years=dict(worst=usd(min(annual)),worst_start=starts[annual.index(min(annual))],
                             best=usd(max(annual)),best_start=starts[annual.index(max(annual))],
                             starts=len(annual),median=usd(median(annual)),below_40000=sum(v<40000 for v in annual),
                             reached_88000=sum(v>=88000 for v in annual),
                             ahead_equal=sum(v>get("equal",t)["cash"] for v,t in zip(annual,starts)),
                             ahead_spy=sum(v>get("spy",t)["cash"] for v,t in zip(annual,starts))))
    names=sorted({x["rule"].split("_minus_")[1] for x in result["runs"] if "_minus_" in x["rule"]})
    worst=min(names,key=lambda s:get("filter_minus_"+s)["cash"])
    omission=[dict(symbol=s,filtered=usd(get("filter_minus_"+s)["cash"]),
                   equal=usd(get("equal_minus_"+s)["cash"]),
                   change=usd(get("filter_minus_"+s)["cash"]-get("equal_minus_"+s)["cash"])) for s in names]
    alt=get("filter")
    base=get("equal")
    omit=Counter(sym for m in result["decisions"] for sym in m["out"])
    counts=Counter(len(m["out"]) for m in result["decisions"])
    gaps={}
    gates={}
    for period,bp in (("full",5),("early",5),("late",5),("full",20),("full",1)):
        v=get("filter",period,bp)["cash"]
        delta={k:v-get(k,period,bp)["cash"] for k in ("equal","spy","cash")}
        tag=period+"_"+str(bp)
        gaps[tag]={k:usd(d) for k,d in delta.items()}
        if bp!=1:
            gates[tag]=all(d>0 for d in delta.values())
    gates["lower_drawdown"]=alt["drawdown"]<base["drawdown"]
    gates["without_strongest"]=get("filter_minus_"+worst)["cash"]>get("equal_minus_"+worst)["cash"]
    return dict(scope="US adjusted research only",coverage=dict(start="2016-01",end="2026-06",months=126,
                unknown_fills=True,missing_required_proxy_prices=0,untouched_dates=0),
                capital_usd="40000.00",monthly_benchmark_usd="4000.00",trading_permission=False,
                cases=out,change_vs_controls=gaps,omission=omission,most_important_direct=worst,
                ticket_months=126*8,held_in_cash=sum(omit.values()),months_with_cash=126-counts[0],
                per_company=dict(sorted(omit.items())),cash_slots_per_month={str(i):n for i,n in sorted(counts.items())},
                change_in_turnover=usd(alt["turnover"]-base["turnover"]),
                change_in_fees=usd(alt["fees"]-base["fees"]),
                drawdown_reduction_pp=f"{100*(base['drawdown']-alt['drawdown']):.4f}",
                gates=gates,passes=all(gates.values()),closure_goal=alt["closures"]>=100,
                growth_goal=alt["gain"]>=4000*126,agreement=agreement)
