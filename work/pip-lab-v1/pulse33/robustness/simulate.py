"""Run the historical PIP spot comparison. Standard-library, offline, read-only."""
import json
import sys
from collections import Counter
from decimal import Decimal as D, ROUND_DOWN, ROUND_HALF_EVEN, localcontext
from pathlib import Path

HERE=Path(__file__).resolve().parent
if __name__=="__main__":
    sys.path.insert(0,str(HERE))
import replay as r


def explain_gap(panel,rules,calendar,span,cost,budget,strategy,exc,prefix):
    """Trace the halted prefix only. No continuation or outcome is imputed."""
    rate=r.COSTS[cost]
    steps=calendar[r.SPANS[span]:]
    bought=closed=0
    cash=budget
    skips=Counter()
    positions={}
    stops=[]
    for i,cycle in enumerate(steps):
        maximum=(cash/D(10)).quantize(D(".01"),rounding=ROUND_DOWN)
        for s in sorted(r.picks(strategy,cycle,i==0)):
            p=panel[s][cycle.entry].opening
            units=r.units(maximum,p,rate,rules[s])
            why=r.refusal(units,p,rules[s],panel[s][cycle.entry-r.DAY].volume)
            if why:
                skips[why]+=1
                stops.append({"month":cycle.month,"asset":s,"reason":why})
                continue
            debit=units*p*(1+rate)
            r.require(debit<=maximum<=cash and s not in positions,"invalid prefix")
            cash-=debit
            positions[s]=(units,debit,units*p*rate)
            bought+=1
        if strategy=="Hold" and cycle.exit!=r.LAST:
            continue
        for s in sorted(positions):
            units,debit,buy_fee=positions[s]
            p=panel[s][cycle.exit].close
            volume=panel[s][cycle.exit-r.DAY].volume
            why=r.refusal(units,p,rules[s],volume)
            if why:
                r.require(str(exc)==f"unsupported sale {s} {cycle.exit} {why}","mismatched halt")
                r.require(bought==closed+len(positions),"prefix exposure")
                held_fields=("end_usd net_usd monthly_net_usd first12_net_usd first12_open_positions "
                             "later_monthly_net_usd fees_usd loss_months worst_month worst_month_usd "
                             "drawdown_pct drawdown_from drawdown_to reached_4000_months biggest_contributor "
                             "biggest_contribution_usd mean_goal_met first_year_goal_met").split()
                return dict.fromkeys(held_fields) | dict(
                    strategy=strategy,span=span,budget_usd=r.cash(budget),cost=cost,
                    months=len(steps),completed_months=i,status="withheld",simulated_fills=bought+closed,
                    completed_sales=closed,refused=sum(skips.values()),refusal_reasons=dict(skips),
                    open_positions=len(positions),open_assets=sorted(positions),blocked_exit=str(cycle.exit),
                    blocked_asset=s,blocked_reason=why,blocked_units=f"{units:.8f}",
                    required_share_pct=f"{units*100/volume:.8f}",denied_buys=stops)
            credit=units*p*(1-rate)
            cash+=credit
            prefix.append(dict(entry=str(cycle.entry),exit=str(cycle.exit),name=s,units=f"{units:.8f}",
                               debit=f"{debit:.12f}",credit=f"{credit:.12f}",
                               fees=f"{buy_fee+units*p*rate:.12f}",net=f"{credit-debit:.12f}"))
            closed+=1
            del positions[s]
    raise r.DataGap("halt did not reproduce")


def limits():
    return [
        "Historical Binance USDT spot bars at USD parity, not a Solana route or live order.",
        "December 2026 size and notional checks are retrospective stress assumptions.",
        "One percent prior-day volume is a study limit, not verified depth or an exchange rule.",
        "Daily prints and settlement before the next entry are hypothetical. Taxes, access, conversion and slippage remain unknown.",
        "Surviving coins and overlapping spans are not independent forward observations. No withdrawals."
    ]


def calculate():
    panel,rules=r.archive()
    calendar=r.schedule(panel)
    cases=[]
    comparisons=[]
    followup=[]
    monthly=[]
    fills=[]
    for span in r.SPANS:
        for budget in r.BUDGETS:
            for cost in r.COSTS:
                scenarios={}
                for strategy in r.STRATEGIES:
                    key=(span,cost,budget,strategy)
                    fields=dict(span=span,cost=cost,budget_usd=r.cash(budget),strategy=strategy)
                    try:
                        result,periods,trades,amounts=r.run_case(panel,rules,calendar,*key)
                    except r.DataGap as exc:
                        prefix=[]
                        result=explain_gap(panel,rules,calendar,*key,exc,prefix)
                        fills.extend(dict(fields,**t) for t in prefix)
                    else:
                        result.update(completed_months=len(periods),open_positions=0)
                        for m in periods:
                            monthly.append(dict(fields,month=m["month"],cash_usd=f"{m['cash']:.12f}",
                              liquidation_usd=f"{m['liquid']:.12f}",change_usd=f"{m['change']:.12f}",
                              open_positions=m["open_count"]))
                        fills.extend(dict(fields,**t) for t in trades)
                        scenarios[strategy]=(result,periods,trades,amounts)
                    cases.append(result)
                if budget!=40000:
                    continue
                if "Quiet" not in scenarios:
                    comparisons.append(dict(span=span,cost=cost,status="withheld",beats_both=None))
                    continue
                q,periods,trades,amounts=scenarios["Quiet"]
                def ending(name):
                    return scenarios[name][1][-1]["liquid"]
                deltas={name:r.cash(ending("Quiet")-ending(name)) for name in r.STRATEGIES
                        if name!="Quiet" and name in scenarios}
                tests=("Fixed","Loud")
                beats=all(ending("Quiet")>ending(s) and D(q["drawdown_pct"])<D(scenarios[s][0]["drawdown_pct"])
                          for s in tests) if all(p in scenarios for p in tests) else None
                comparisons.append(dict(span=span,cost=cost,status="settled",beats_both=beats,quiet_minus_usd=deltas))
                contributor=q["biggest_contributor"]
                omitted,alternate,_,_=r.run_case(panel,rules,calendar,span,cost,budget,"Quiet",contributor)
                best=max(periods,key=lambda m:m["change"])
                ex_best=ending("Quiet")-budget-max(D(0),best["change"])
                followup.append(dict(span=span,cost=cost,omitted=contributor,
                    contribution_usd=r.cash(amounts[contributor]),end_usd=omitted["end_usd"],
                    net_usd=omitted["net_usd"],completed_sales=omitted["completed_sales"],
                    omitted_minus_usd={s:r.cash(alternate[-1]["liquid"]-ending(s)) for s in ("Fixed","Loud","Hold")},
                    best_month=best["month"],best_month_net_usd=r.cash(best["change"]),
                    net_less_best_month_usd=r.cash(ex_best),
                    calendar_net_usd={str(y):r.cash(sum(m["change"] for m in periods if int(m["month"][:4])==y))
                                      for y in range(int(periods[0]["month"][:4]),2027)}))
    report=dict(research_only=True,orders=0,study="Prior downside and monthly spot positions",
          source="PIP-173 retained daily Binance USDT spot series",source_sha256=r.PIN,
          assets=list(r.SYMBOLS),coverage=dict(start=str(r.FIRST),end=str(r.LAST),days_each=r.DAYS,
           bars=len(panel)*r.DAYS,missing_sessions=0,eligible_months=len(calendar),late_months=35,
           reference_asof="2026-12-28",withheld_paths=sum(t["status"]=="withheld" for t in cases)),
          cost_bps_per_side={"Base":20,"Stress":50},budget_share_pct=10,
          simulated_fills=sum(t["simulated_fills"] for t in cases),
          counts_note="Fills count overlapping alternatives and exclude omission diagnostics. No live trades.",
          cases=cases,comparison=comparisons,followup=followup,limits=limits())
    return report,{"Schedule.csv":r.schedules(calendar),"Months.csv":r.lines(monthly),"Settled.csv":r.lines(fills)}


def run():
    try:
        with localcontext(prec=50,rounding=ROUND_HALF_EVEN):
            return calculate()[0]
    except (r.DataGap, FileNotFoundError, OSError, ValueError, ArithmeticError) as exc:
        return dict(research_only=True,orders=0,status="input_held",cases=[],simulated_fills=0,
                    reason=str(exc) if isinstance(exc,r.DataGap) else type(exc).__name__)


if __name__=="__main__":
    payload=json.dumps(run(),separators=(",",":"),ensure_ascii=True,allow_nan=False)
    sys.stdout.buffer.write(payload.encode("ascii")+b"\n")
