"""Fixed-clock compounding and fixed-size ledgers. No prices are downloaded or estimated."""
from collections import Counter
import math
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from source_clock import (FIRST, YEAR, END, RATES, PREFIX, CENT, UNIT, HOUR, OLD_STYLE,
                         first, iso, ym, months, shift, check)

START=40_000*UNIT
FLAT=3_100*UNIT
CEILING=4_100*UNIT
MINIMUM=42*CENT
ANNUAL=48_000*UNIT
FOUR=4_000*UNIT
TEN=10_000*UNIT
CASES=("moving","flat")
ACCOUNT_KEYS=("n","wins","stops","gross","fixed","proportional","debits","credits","draw",
              "minimum","maximum","first_block","net","end","sol","best","best_decision",
              "no_best_net","no_best_n","no_best_block","four","ten","negative","positive")
MONTH_KEYS=("month","opening","buys","n","net","end","debits","credits","cash_end","open_cost")
TRADE_KEYS=("decision","symbol","entry","sale","reason","ratio_hex","opening","principal","debit","credit",
            "gross","net","end")


def price(principal,ratio,rate):
    q,f=RATES[rate]
    check(type(principal) is int and principal>0 and math.isfinite(ratio) and ratio>0)
    gross=math.floor(principal*ratio)-principal
    debit=principal+f
    credit=math.floor(principal*((UNIT-q)/UNIT)**2*ratio)-f
    net=credit-debit
    check(gross-net>=2*f)
    return debit,credit,gross,net


def ticket(balance,case,fixed):
    check(type(balance) is int and balance>=0 and case in CASES)
    if case=="flat":
        return fixed
    principal=(balance*31//4_000_000)*CENT
    check(400*principal<=31*balance<400*(principal+CENT))
    return principal


def admission(balance,free,principal,rate,case,ceiling):
    _,fee=RATES[rate]
    requested=principal+2*fee
    if principal<MINIMUM:
        return "minimum"
    if requested>free:
        return "cash"
    if requested>balance//10:
        return "fraction"
    if case=="flat" and requested>ceiling:
        return "fixed cap"
    return "funded"


def month_rows(trades,start,left,right,block):
    rows=[]
    settled=free=start
    for label in months(left,right):
        a,b=first(label),first(shift(label))
        if block is not None and block<b:
            break
        opening=settled
        bought=[t for t in trades if a<=t[2]<b]
        sold=[t for t in trades if a<=t[3]<b]
        outstanding=[t for t in trades if t[2]<b<=t[3]]
        check(len(outstanding)<=1)
        debit=sum(t[8] for t in bought)
        credit=sum(t[9] for t in sold)
        net=sum(t[11] for t in sold)
        settled+=net
        free+=credit-debit
        open_cost=sum(t[8] for t in outstanding)
        check(settled==free+open_cost and free>=0)
        row=dict(month=label,opening=opening,buys=len(bought),n=len(sold),net=net,end=settled,
                 debits=debit,credits=credit,cash_end=free,open_cost=open_cost)
        check(tuple(row)==MONTH_KEYS)
        rows.append(row)
    return rows


def project(offers,case,rate,start,fixed,ceiling,left,right):
    """All sales remain assigned to their chosen entry. No cash is freed at an equal review stamp."""
    a,b=first(left),first(right)
    check(a<b and type(start) is int and start>0)
    balance=free=peak=start
    draw=largest_rate=0
    d_first=d_last=p_first=p_last=None
    peak_time=a
    sold_through=-1
    trades=[]
    denied=None
    reason=None
    charge=RATES[rate][1]
    for event in offers:
        d=event["decision"]
        if d<a or d>=b:
            continue
        check(d>sold_through and event["entry"]==d+HOUR and event["entry"]<=event["sale"]<b,
              "overlap or unsupported endpoint")
        check(free==balance)
        principal=ticket(balance,case,fixed)
        decision=admission(balance,free,principal,rate,case,ceiling)
        if decision!="funded":
            denied=d
            reason=decision
            break
        ratio=float.fromhex(event["ratio_hex"])
        check(ratio.hex()==event["ratio_hex"])
        debit,credit,gross,net=price(principal,ratio,rate)
        free-=debit
        check(free>=charge)
        opening=balance
        free+=credit
        balance+=net
        check(free==balance and balance>=0)
        trades.append([d,event["symbol"],event["entry"],event["sale"],event["reason"],event["ratio_hex"],
                       opening,principal,debit,credit,gross,net,balance])
        sold_through=event["sale"]
        if balance>peak:
            peak=balance
            peak_time=sold_through
        if peak-balance>draw:
            draw=peak-balance
            d_first,d_last=peak_time,sold_through
        if (peak-balance)/peak>largest_rate:
            largest_rate=(peak-balance)/peak
            p_first,p_last=peak_time,sold_through
    by_month=month_rows(trades,start,left,right,denied)
    net=balance-start
    check(sum(t[11] for t in trades)==net==sum(t[9]-t[8] for t in trades))
    check(all(t[7]%CENT==0 and t[8]+charge<=t[6]//10 for t in trades))
    if denied is None:
        check(len(by_month)==len(list(months(left,right))) and by_month[-1]["end"]==balance)
        check(sum(r["net"] for r in by_month)==net and by_month[-1]["open_cost"]==0)
    return dict(trades=trades,monthly=by_month,draw=draw,peak=peak,draw_start=d_first,draw_end=d_last,
                worst_pct=round(100*largest_rate,10),pct_start=p_first,pct_end=p_last,block=denied,
                blocked_by=reason,net=net,end=balance,gross=sum(t[10] for t in trades))


def control(clock,horizon,rate,start=START,fixed=FLAT):
    offer=clock["sol"][horizon]
    check(offer["entry"]==first(FIRST)+HOUR and offer["sale"]==first(PREFIX[horizon])-HOUR)
    ratio=offer["closing"]/offer["opening"]
    check(ratio.hex()==offer["ratio_hex"])
    debit,credit,gross,net=price(fixed,ratio,rate)
    check(admission(start,start,fixed,rate,"flat",CEILING)=="funded")
    return dict(**offer,principal=fixed,debit=debit,credit=credit,net=net,gross=gross,fees=gross-net,
                cash=start,sol_end=start+net)


def summarize(clock,case,rate,horizon,base):
    """Delete one winning event and rerun sizing from the original start on the remaining clock."""
    trades=base["trades"]
    monthly=base["monthly"]
    _,fee=RATES[rate]
    held=control(clock,horizon,rate)
    fixed=2*fee*len(trades)
    blocked=base["block"] is not None
    best=max((t for t in trades if t[11]>0),key=lambda t:t[11],default=None) if not blocked else None
    dropped=None if best is None else best[0]
    omission=None
    if not blocked:
        filtered=[e for e in clock["entries"] if e["decision"]!=dropped]
        omission=project(filtered,case,rate,START,FLAT,CEILING,FIRST,PREFIX[horizon])
        if omission["block"] is None:
            check(len(omission["trades"])==len(trades)-int(best is not None))
            check(all(t[0]!=dropped for t in omission["trades"]))
            if case=="flat":
                check(omission["net"]==base["net"]-(best[11] if best else 0))
    nbest=None if omission is None or omission["block"] is not None else omission["net"]
    account=dict(n=len(trades),wins=sum(t[11]>0 for t in trades),stops=sum(t[4]=="stop" for t in trades),
            gross=base["gross"],fixed=fixed,proportional=base["gross"]-base["net"]-fixed,
            debits=sum(t[8] for t in trades),credits=sum(t[9] for t in trades),draw=base["draw"],
            minimum=min((t[7] for t in trades),default=None),maximum=max((t[7] for t in trades),default=None),
            first_block=base["block"],net=None if blocked else base["net"],end=None if blocked else base["end"],
            sol=held["net"],best=None if blocked else best[11] if best else 0,best_decision=dropped,no_best_net=nbest,
            no_best_n=None if blocked else len(omission["trades"]),
            no_best_block=None if blocked else omission["block"],
            four=None if blocked else sum(r["net"]>=FOUR for r in monthly),
            ten=None if blocked else sum(r["net"]>=TEN for r in monthly),
            negative=None if blocked else sum(r["net"]<0 for r in monthly),
            positive=None if blocked else sum(r["net"]>0 for r in monthly))
    check(tuple(account)==ACCOUNT_KEYS and base["net"]==account["credits"]-account["debits"])
    check(account["fixed"]+account["proportional"]==base["gross"]-base["net"])
    if not blocked:
        check(sum(r["net"] for r in monthly)==account["net"])
    named=Counter()
    by_role=Counter()
    index={e["decision"]:e for e in clock["entries"]}
    for t in trades:
        named[t[1]]+=t[11]
        by_role[str(index[t[0]]["role"])]+=t[11]
    check(sum(named.values())==sum(by_role.values())==base["net"])
    descriptive=dict(worst_pct=base["worst_pct"],peak=base["peak"],
        draw_start=iso(base["draw_start"]),draw_end=iso(base["draw_end"]),
        pct_start=iso(base["pct_start"]),pct_end=iso(base["pct_end"]),
        block_reason=base["blocked_by"],control=held,
        above_initial=sum(t[7]>FLAT for t in trades),below_initial=sum(t[7]<FLAT for t in trades),
        unchanged=sum(t[7]==FLAT for t in trades),per_name=dict(named),per_role=dict(by_role),
        minutes_inclusive=sum((t[3]-t[2]+HOUR)//60 for t in trades),
        largest_all_in_pct=round(max((100*(t[7]+2*fee)/t[6] for t in trades),default=0),10),
        first_ticket=trades[0][7] if trades else None,last_ticket=trades[-1][7] if trades else None,
        best_symbol=best[1] if best else None,best_entry=iso(best[2]) if best else None,
        best_sale=iso(best[3]) if best else None,best_principal=best[7] if best else None,
        without_resizing_impact=None if blocked else base["net"]-account["best"],
        cost_of_resizing_after_omission=None if nbest is None else nbest-(base["net"]-account["best"]),
        strongest_month=max(monthly,key=lambda m:m["net"],default=None),
        weakest_month=min(monthly,key=lambda m:m["net"],default=None),
        cross_month=sum(ym(t[2])!=ym(t[3]) for t in trades))
    return account,descriptive,omission


def targets(path,horizon):
    book=path[horizon]
    count=12 if horizon=="year" else 16
    if book["first_block"] is not None:
        return {"supported":False}
    return dict(supported=True,profit=book["net"]>0,beats_sol=book["net"]>book["sol"],
        sales_100=book["n"]>=100,without_best=book["no_best_net"] is not None and book["no_best_net"]>0,
        balance_48k=book["end"]>=ANNUAL,earned_48k=book["net"]>=ANNUAL if horizon=="year" else None,
        mean_four=book["net"]>=FOUR*count,mean_ten=book["net"]>=TEN*count,
        every_four=book["four"]==count,every_ten=book["ten"]==count,
        four_months=book["four"],ten_months=book["ten"],
        award_gap=ANNUAL-book["net"] if horizon=="year" else None,
        flat_months=count-book["positive"]-book["negative"])


def difference(moving,flat):
    if moving["first_block"] is not None or flat["first_block"] is not None:
        return None
    delta=moving["net"]-flat["net"]
    gross=moving["gross"]-flat["gross"]
    fixed=moving["fixed"]-flat["fixed"]
    variable=moving["proportional"]-flat["proportional"]
    check(delta==gross-fixed-variable and fixed==0)
    return dict(net=delta,gross=gross,fixed=fixed,proportional=variable)


def build(clock):
    paths,details,omissions,checks,attribution={},{},{},{},{}
    for case in CASES:
        for rate in RATES:
            key=case+"|"+rate
            results={h:project(clock["entries"],case,rate,START,FLAT,CEILING,FIRST,stop)
                     for h,stop in PREFIX.items()}
            year,full=results["year"],results["full"]
            check([t for t in full["trades"] if t[3]<first(YEAR)]==year["trades"])
            check([m for m in full["monthly"] if m["month"]<YEAR]==year["monthly"])
            body=dict(trades=full["trades"],monthly=full["monthly"])
            detail={}
            omit={}
            for h,base in results.items():
                body[h],detail[h],omit[h]=summarize(clock,case,rate,h,base)
            paths[key]=body
            details[key]=detail
            omissions[key]=omit
            checks[key]={h:targets(body,h) for h in PREFIX}
    for rate in RATES:
        up,ref=paths["moving|"+rate],paths["flat|"+rate]
        diffs={h:difference(up[h],ref[h]) for h in PREFIX}
        final_months=None
        if None not in diffs.values():
            check([t[:6] for t in up["trades"]]==[t[:6] for t in ref["trades"]])
            final_months={k:diffs["full"][k]-diffs["year"][k] for k in diffs["full"]}
            check(final_months["net"]==sum(r["net"] for r in up["monthly"][12:])-
                                      sum(r["net"] for r in ref["monthly"][12:]))
        diffs["last_four"]=final_months
        attribution[rate]=diffs
    improved=all(d is not None and d["net"]>0 for rate in ("standard","higher")
                 for d in attribution[rate].values())
    return paths,details,omissions,dict(targets=checks,effects=attribution,sustained_improvement=improved)
