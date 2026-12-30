"""Frozen capacity comparison. Reads prior controls and the same archived, public daily data."""
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal as D, ROUND_DOWN
from pathlib import Path

HERE=Path(__file__).resolve().parent
PREVIOUS=HERE.parent
BASE_PIN="1994a3d60340f33e41e7bfdcc4090f64fb8775648882833448c425a00ee0c0b4"
PLAN_PIN="2952fbc4453559db71d105c9d10faa68bab5207afe6e02810f3a46be82caea80"


def pinned(path,pin):
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=pin:
        raise ValueError("input mismatch: "+path.name)
    return raw


def prior():
    """Check the original team's offline reader before reusing it. Do not run prior accounts."""
    pinned(HERE/"Plan.md",PLAN_PIN)
    seals=json.loads(pinned(PREVIOUS/"Pins.json",BASE_PIN))
    def read(name):
        return pinned(PREVIOUS/name,seals[name])
    read("replay.py")
    sys.path.insert(0,str(PREVIOUS))
    try:
        import replay as r
    finally:
        sys.path.pop(0)
    if Path(r.__file__).resolve()!=PREVIOUS/"replay.py":
        raise ValueError("unexpected archived reader")
    panel,rules=r.archive()
    calendar=r.schedule(panel)
    r.require(read("Schedule.csv")==r.schedules(calendar).encode(),"nomination drift")
    old=json.loads(read("Result.json"))
    roster={(row["span"],D(row["budget_usd"]),row["cost"],row["strategy"]):row
            for row in old["cases"]}
    r.require(old["research_only"] and old["orders"]==0 and len(roster)==40,"unverified prior run")
    passive=defaultdict(dict)
    for row in csv.DictReader(read("Months.csv").decode("utf-8").splitlines()):
        if row["strategy"]!="Hold":
            continue
        seq=passive[row["span"],D(row["budget_usd"]),row["cost"]]
        r.require(row["month"] not in seq,"duplicate passive month")
        seq[row["month"]]=D(row["change_usd"])
    return r,panel,rules,calendar,roster,passive


def size(bars,signal,day,starting_cash):
    # Exactly 28 completed UTC dates. First day of the order month is excluded.
    proxy=min(bars[signal-i*day].close*bars[signal-i*day].volume for i in range(28))
    unconstrained=starting_cash/10
    ceiling=proxy/100
    plain=unconstrained.quantize(D(".01"),rounding=ROUND_DOWN)
    limited=min(unconstrained,ceiling).quantize(D(".01"),rounding=ROUND_DOWN)
    return plain,limited,ceiling<unconstrained


def compare(r,panel,rules,calendar,roster,passive,span,budget,cost):
    keys=(span,budget,cost)
    which=calendar[r.SPANS[span]:]
    rate=r.COSTS[cost]
    fields=dict(span=span,cost=cost,budget_usd=r.cash(budget))
    previous={s:roster[(*keys,s)] for s in ("Quiet","Hold","Fixed","Cash")}
    controls={s:item["end_usd"] for s,item in previous.items()}
    old_status={s:item["status"] for s,item in previous.items()}
    marks=passive[keys]
    r.require(list(marks)==[m.month for m in which],"passive calendar mismatch")
    r.require(r.cash(sum(marks.values())+budget)==controls["Hold"],"passive endpoint mismatch")
    sizer=[]
    monthly=[]
    sales=[]
    cash=peak=budget
    positions={}
    blocked=None
    refusals=Counter()
    bindings=changes=buys=0
    proxy_cuts=dd=fees=D(0)
    name_net=defaultdict(D)
    for step in which:
        opening_cash=cash
        r.require(not positions,"a previous position is still held")
        plan={s:size(panel[s],step.signal,r.DAY,opening_cash) for s in sorted(step.quiet)}
        capped=0
        for s,(plain,limited,binding) in plan.items():
            bindings+=int(binding)
            capped+=int(binding)
            changes+=int(limited<plain)
            proxy_cuts+=plain-limited
            coin=panel[s]
            px=coin[step.entry].opening
            amount=r.units(limited,px,rate,rules[s])
            why=r.refusal(amount,px,rules[s],coin[step.entry-r.DAY].volume)
            sizer.append(dict(fields,month=step.month,signal=str(step.signal),name=s,
                              plain_cents=int(plain*100),limited_cents=int(limited*100),
                              units=format(amount,".8f"),status=why or "bought"))
            if why:
                refusals[why]+=1
                continue
            gross=amount*px
            debit=gross*(1+rate)
            r.require(0<debit<=limited<=plain<=opening_cash/10 and cash>=debit,"buy funding")
            positions[s]=(amount,debit,gross*rate)
            cash-=debit
            fees+=gross*rate
            buys+=1
        r.require(cash>=opening_cash*D(".70"),"cash reserve")
        # Day one carries all cash. Measure each open position at daily closes net of the sale fee.
        dt=step.entry
        while dt<step.exit:
            net=cash+sum(q*panel[s][dt].close*(1-rate) for s,(q,_,_) in positions.items())
            peak=max(peak,net)
            dd=max(dd,(peak-net)/peak)
            dt+=r.DAY
        for s in sorted(positions):
            amount,debit,buy_fee=positions[s]
            px=panel[s][step.exit].close
            support=panel[s][step.exit-r.DAY].volume
            why=r.refusal(amount,px,rules[s],support)
            if why:
                blocked=dict(blocked_exit=str(step.exit),blocked_asset=s,blocked_reason=why,
                             blocked_units=format(amount,".8f"),
                             required_share_pct=format(100*amount/support,".8f"),
                             open_assets=sorted(positions))
                break
            gross=amount*px
            exit_fee=gross*rate
            credit=gross-exit_fee
            cash+=credit
            fees+=exit_fee
            name_net[s]+=credit-debit
            sales.append(dict(fields,entry=str(step.entry),exit=str(step.exit),name=s,units=format(amount,".8f"),
                              debit=format(debit,".12f"),credit=format(credit,".12f"),
                              fees=format(buy_fee+exit_fee,".12f"),net=format(credit-debit,".12f")))
            del positions[s]
        if blocked:
            break
        r.require(abs(cash-budget-sum(name_net.values()))<D("1e-24"),"net sale accounting")
        peak=max(peak,cash)
        dd=max(dd,(peak-cash)/peak)
        monthly.append(dict(fields,month=step.month,cash=cash,change=cash-opening_cash,hold_change=marks[step.month],
                            excess=cash-opening_cash-marks[step.month],capped=capped))
    r.require(buys==len(sales)+len(positions) and len(sizer)==buys+sum(refusals.values()),"ticket count")
    common=dict(fields,strategy="Capped",months=len(which),completed_months=len(monthly),
                simulated_fills=buys+len(sales),completed_sales=len(sales),refused=sum(refusals.values()),
                refusal_reasons=dict(refusals),open_positions=len(positions),capped_slots=bindings,
                reduced_budgets=changes,attempted_slots=len(sizer),unattempted_slots=len(which)*3-len(sizer),
                ceiling_reduction_usd=r.cash(proxy_cuts),controls=controls,control_status=old_status)
    if blocked:
        values=dict.fromkeys(("end_usd net_usd monthly_net_usd first12_net_usd later_monthly_net_usd "
                              "fees_usd worst_month worst_month_usd loss_months drawdown_pct capped_months "
                              "excess_hold_usd excess_quiet_usd excess_fixed_usd mean_goal_met first_year_goal_met").split())
        return dict(common,status="withheld",**values,**blocked),sizer,monthly,sales
    total=cash-budget
    first=monthly[11]["cash"]-budget
    low=min(monthly,key=lambda t:t["change"])
    def gap(other):
        return None if controls[other] is None else r.cash(cash-D(controls[other]))
    out=dict(common,status="settled" if buys else "unfunded",end_usd=r.cash(cash),net_usd=r.cash(total),
             monthly_net_usd=r.cash(total/len(which)),first12_net_usd=r.cash(first),
             later_monthly_net_usd=r.cash((total-first)/(len(which)-12)),fees_usd=r.cash(fees),
             worst_month=low["month"] if low["change"]<0 else None,worst_month_usd=r.cash(low["change"]),
             loss_months=sum(m["change"]<0 for m in monthly),drawdown_pct=r.cash(dd*100),
             capped_months=sum(m["capped"]>0 for m in monthly),excess_hold_usd=gap("Hold"),
             excess_quiet_usd=gap("Quiet"),excess_fixed_usd=gap("Fixed"),
             mean_goal_met=(total>=len(which)*4000) if budget==40000 else None,
             first_year_goal_met=(first>=48000) if budget==40000 else None)
    return out,sizer,monthly,sales


def primary():
    engine,panel,rules,calendar,old,hold=prior()
    paths=[]
    for span in engine.SPANS:
        for budget in engine.BUDGETS:
            for cost in engine.COSTS:
                paths.append(compare(engine,panel,rules,calendar,old,hold,span,budget,cost))
    return engine,paths

