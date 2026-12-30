"""Historical concentration and cash-out sensitivity. No account, fresh inputs, orders or writes."""
import csv,json,runpy
from decimal import Decimal as D, ROUND_CEILING, localcontext
from hashlib import sha256
from pathlib import Path

HERE=Path(__file__).resolve().parent
OLD=HERE.parent/"fractional"
LAB=HERE.parents[2]
FX=LAB/"teams/fx_translation"
PLAN="0bc4645c2ebfe31886cf23e5d8ccfb2a5303d55f5cb8bd16d00708e629e25cd6"
SUPP="0f1d127b4d7c9bc5020d5958726bfa5d557d02bdda437595eab9ffc417d7c2ae"
ENGINE="14f2489cc4b110f4ac3b7c30a5806df08d84c15307b23f5b707340e94b571101"
ORIGINAL="caf324ad3ffd5b8601f12a90715956f17c679a7b3286c0e284302ed89b1cd43d"
RATES="9190d8ecb3094a99ca1007e82a035536ca53c071993bbd28081424940b7bcacc"
OPEN=D(8)
CENT=D(".01")


def need(ok,msg):
    if not ok:
        raise ValueError(msg)


def sealed(path,digest):
    data=path.read_bytes()
    need(sha256(data).hexdigest()==digest,"drift "+path.name)
    return data


def cents(n):
    need(n.is_finite() and n*100==int(n*100),"not cents")
    return int(n*100)


def rate_table():
    sealed(FX/"Source.json","068a46bac863b30dae63db1743b6236e246c4065de7eff2e6994bb995d389e27")
    need(json.loads((FX/"Receipt.json").read_bytes())["sha256"]["Derived.csv"]==RATES,"currency receipt")
    rows=csv.DictReader(sealed(FX/"Derived.csv",RATES).decode("ascii").splitlines())
    results={}
    for r in rows:
        day=r["date"]
        v=D(r["ils_per_usd"])
        need(v.is_finite() and v>0 and day not in results,"reference")
        results[day]=v
    need(len(results)==187 and list(results)==sorted(results),"currency date order")
    return results


def money(n):
    return format(n,".2f")


def convert(value):
    return min(D(40),(D(".015")*value).quantize(CENT,rounding=ROUND_CEILING))


def translation(start,converted,opening,closing):
    if opening is None or closing is None:
        return None
    initial=start*opening
    final=converted*closing
    return dict(opening_ils=money(initial),ending_reference_ils=money(final),
                net_reference_ils=money(final-initial),nominal_loss=final<initial)


def outcome(actual,cash,opening,closing):
    before=cash-convert(OPEN)
    fee=convert(before)
    local=before-fee
    need(before>fee and local>0,"conversion")
    return dict(cash_cents=cents(cash),cushion_cents=cents(cash-OPEN),
        erased_gain_pct=format((actual-cash)*100/(actual-OPEN),".6f") if actual>OPEN else None,
        converted_cents=cents(local),converted_net_cents=cents(local-OPEN),
        outgoing_conversion_cents=cents(fee),required_ratio=format(OPEN/local,".10f"),
        valuation=translation(OPEN,local,opening,closing),
        fee_only_shortfall_cents={str(f):max(0,100*f-cents(cash)) for f in (35,50)},
        wire_principal_shortfall_cents={str(f):max(0,800+100*f-cents(cash)) for f in (35,50)})


def boundary(exit_value):
    # Monotone on the measured tiny orders. Grouped fee amounts remain constant.
    lo,hi=-1,10000
    while hi-lo>1:
        mid=(hi+lo)//2
        y=exit_value(drop=mid)
        if y is not None and y>=OPEN:
            lo=mid
        else:
            hi=mid
    last=exit_value(drop=lo) if lo>=0 else None
    first=exit_value(drop=hi)
    need((last is None or last>=OPEN) and (first is None or first<OPEN),"neighbor")
    return dict(max_drop_bp=lo if lo>=0 else None,at_bound_cents=cents(last) if last is not None else None,
                first_failed_drop_bp=hi,next_cents=cents(first) if first is not None else None)


def build():
    sealed(HERE/"Plan.md",PLAN)
    sealed(HERE/"CurrencyPlan.md",SUPP)
    frozen=json.loads(sealed(OLD/"Result.json",ORIGINAL))
    sealed(OLD/"simulate.py",ENGINE)
    model=runpy.run_path(str(OLD/"simulate.py"))
    report,detail=model["build"]()
    need(report==frozen,"original report")
    data=model["calendar"]()
    quotes=rate_table()
    cases=[]
    translations=[]
    with localcontext() as ctx:
        ctx.prec=70
        for start in ("2020-01","2024-01"):
            prices,entry,ends=model["panel"](data,start)
            opening_day=max(d for d in prices if d<entry)
            need(opening_day.month==12 and opening_day.year==entry.year-1,"opening date")
            opening=quotes.get(str(opening_day))
            for n in (12,len(ends)):
                last=ends[n-1]
                closing=quotes.get(str(last))
                translations.append(dict(start=start,months=n,prior_december=str(opening_day),endpoint=str(last),
                   cash_only=outcome(OPEN,OPEN,opening,closing)))
                selected={}
                for name in ("SPY","Pair"):
                    base=detail[start,"Base",name][:n]
                    selected[name]=max(range(n),key=lambda i:base[i]["change"])
                    need(base[selected[name]]["change"]>0,"flat diagnostic")
                for name,other in (("SPY","Pair"),("Pair","SPY")):
                    offers={s:D(v) for s,v in zip(model["ASSETS"],model["RULES"][name],strict=True) if D(v)>0}
                    for cost,(rate,ticket) in model["COSTS"].items():
                        series=detail[start,cost,name][:n]
                        qty,free,receipt=model["entry"](prices,entry,offers,D(1),rate,ticket)
                        need(free>=convert(OPEN) and set(qty)==set(offers),"pre-funding")
                        def reprice(omit=None,drop=0):
                            scale=1-D(drop)/10000
                            mark={}
                            for symbol in qty:
                                final=prices[last][symbol]*scale
                                if omit is not None:
                                    prior=entry if omit==0 else ends[omit-1]
                                    final=final*prices[prior][symbol]/prices[ends[omit]][symbol]
                                mark[symbol]=final
                            try:
                                return model["sale"]({last:mark},last,qty,free,rate,ticket,True)["liquidation"]
                            except model["Unpriced"]:
                                return None
                        original=reprice()
                        i,j=selected[name],selected[other]
                        primary,cross=reprice(i),reprice(j)
                        need(original==series[-1]["liquidation"] and primary is not None and cross is not None,
                             "unresolved path")
                        worst=min(series,key=lambda row:row["change"])
                        case=dict(start=start,months=n,policy=name,cost=cost,
                            primary_month=str(ends[i])[:7],cross_month=str(ends[j])[:7],
                            best_base_change_cents=cents(detail[start,"Base",name][i]["change"]),
                            worst_month=worst["date"][:7],worst_change_cents=cents(worst["change"]),
                            minimum_cents=cents(min(row["liquidation"] for row in series)),
                            below_start=sum(row["liquidation"]<OPEN for row in series),
                            losing_months=sum(row["change"]<0 for row in series),
                            gross_mark_usd=format(series[-1]["mark"],".6f"),
                            residual_cash_cents=cents(free),net_sale_cents=cents(original-free),
                            total_fees_cents=cents(receipt["entry_fees"]+series[-1]["exit_fees"]),
                            original=outcome(original,original,opening,closing),
                            primary=outcome(original,primary,opening,closing),
                            cross=outcome(original,cross,opening,closing),**boundary(reprice))
                        cases.append(case)
    need(len(cases)==24 and len(translations)==4,"coverage")
    return dict(research_only=True,orders=0,withdrawn_usd="0.00",actual_ils_received=None,
        conditional_only=True,registered_plan_sha256=PLAN,source_result_sha256=ORIGINAL,
        meaning="Missed gains are retrospective. Opening and exit valuations use retained European Central Bank reference crosses. No actual payouts.",
        cases=cases,exchange_comparisons=translations,
        summary={k:dict(below_eight=sum(r[k]["cash_cents"]<800 for r in cases),
                        below_after_two_conversions=sum(r[k]["converted_cents"]<800 for r in cases),
                        principal_lost_at_reference=sum(r[k]["valuation"]["nominal_loss"] for r in cases if r[k]["valuation"] is not None),
                        missing_reference=sum(r[k]["valuation"] is None for r in cases))
                 for k in ("original","primary","cross")})


if __name__=="__main__":
    print(json.dumps(build(),sort_keys=True,allow_nan=False,separators=(",",":")))
