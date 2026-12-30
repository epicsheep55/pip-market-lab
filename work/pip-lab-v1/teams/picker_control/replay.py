"""PIP-202. Strict broad schedule replay from sealed local PIP-195 calendars."""
import csv
import gzip
import hashlib
import io
import json
import math
import random
import sys
from collections import Counter
from datetime import datetime, UTC
from itertools import combinations, product
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent / "growing_book"
FREEZE = "cfff30ba72bc69c1f546479053b5699ba7f30eb1fe3b26ee0809b0e822310cd4"
HOUR = 3600
CAPITAL = 8_000_000
FIXED = 620_000
ROLES = tuple(range(1, 13))
COSTS = {"standard": (20,3100), "stress": (50,6200), "lower": (10,310)}
SIZES = ("Growth","Flat")
WINDOWS = {"validation": ("2025-08","2026-02","explore"),"later": ("2026-02","2026-08","validation")}


def check(ok, label):
    if not ok:
        raise ValueError(label)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def as_json(data):
    return (json.dumps(data, indent=2, sort_keys=True, allow_nan=False)+"\n").encode()


def table(rows):
    f=io.StringIO(newline="")
    writer=csv.DictWriter(f, list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return f.getvalue().encode()


def read_source(name):
    with (SOURCE/name).open(encoding="utf-8",newline="") as f:
        return [r for r in csv.DictReader(f) if r["group"]=="majors"]


def start(label):
    return int(datetime.fromisoformat(label+"-01T00:00:00+00:00").timestamp())


def shift(label, n):
    year,mo=map(int,label.split("-"))
    yr,m=divmod(12*year+mo-1+n,12)
    return f"{yr:04d}-{m+1:02d}"


def value(stake,ratio,cost):
    """Maintain archived binary64 order. Fees are charged once on each side."""
    check(type(stake) is int and stake>0 and math.isfinite(ratio) and ratio>0, "stake/ratio")
    bp,fee=COSTS[cost]
    factor=((10000-bp)/10000)**2
    proceeds=math.floor((stake*factor)*ratio)
    return math.floor(stake*ratio)-stake,proceeds,proceeds-stake-fee-fee


def ticket(balance,sizing):
    check(sizing in SIZES and type(balance) is int and balance>=0,"invalid size or balance")
    return FIXED if sizing=="Flat" else ((62*balance)//8_000_000)*10_000


def admit(balance,free,sizing,cost):
    amount=ticket(balance,sizing)
    reserve=amount+2*COSTS[cost][1]
    if amount<420000:
        return "minimum",amount
    if 10*reserve>balance or reserve>free:
        return "limit",amount
    return "allow",amount


def score(book,left,cutoff):
    """Sale timestamps and information availability have different cutoffs."""
    check(left<cutoff,"invalid scoring month")
    known,closed,pending,boundary,earlier,no_entry=0,0,0,0,0,0
    latest=gap=None
    for e in book["events"]:
        if e["decision"]>=cutoff:
            continue
        seen=e["observed"]+HOUR
        if seen>=cutoff:
            pending+=1
            boundary+=int(seen==cutoff)
        elif e["kind"]=="unpriced":
            gap=e["observed"]
        elif e["observed"]>=left:
            if e["kind"]=="no_entry":
                no_entry+=1
            else:
                check(e["kind"] in ("stop","time") and type(e["net"]) is int,"unknown sale")
                known+=e["net"]
                closed+=1
                earlier+=int(e["decision"]<left)
                latest=max(latest or seen,seen)
    status="positive" if known>0 else "nonpositive" if closed else "idle"
    if book["earliest"]>left or book["right"]<cutoff:
        status="outside"
    elif gap is not None:
        status="missing"
    return dict(status=status,score=known if status not in ("outside","missing") else None,
                known_net=known,closed=closed,pending=pending,boundary=boundary,earlier_opens=earlier,
                no_entry=no_entry,gap=gap,latest_known=latest)


def choose(by_role):
    positive=[r for r,s in by_role.items() if s["score"] is not None and s["score"]>0]
    return max(positive,key=lambda r:(by_role[r]["score"],-r),default=0)


def source():
    check(digest(ROOT/"Freeze.json")==FREEZE,"changed freeze")
    receipt=json.loads((ROOT/"Freeze.json").read_bytes())
    for rel,h in receipt["sha256"].items():
        check(digest(ROOT/rel)==h,"changed input "+rel)
    issued=json.loads((SOURCE/"Receipt.json").read_bytes())["files"]
    for rel,h in receipt["sha256"].items():
        if rel.startswith("../growing_book/") and not rel.endswith("/Receipt.json"):
            check(issued[Path(rel).name]==h,"earlier receipt mismatch "+rel)
    snap=json.loads((SOURCE/"Calendars.json").read_bytes())
    labels=snap["labels"]
    check(len(labels)==12 and labels[9]=="Long hold","role identities")
    bounds=dict(explore=("2024-08","2025-08"),validation=WINDOWS["validation"][:2],later=WINDOWS["later"][:2])
    books,controls,report={},{},{}
    for phase,(left,right) in bounds.items():
        control=snap["controls"]["majors/"+phase]
        check((control["left"],control["right"])==(left,right),"missing calendar")
        check(control["symbol"]=="SOLUSDT" and control["ratio"]==control["last"]/control["first"],"control")
        controls[phase]=control
        phase_books={}
        counts=Counter()
        for role in ROLES:
            b=snap["calendars"][f"majors/{phase}/{role:02}"]
            check(b["role"]==role and b["earliest"]==start(left) and b["right"]==start(right),"role bounds")
            check((b["right"]-b["earliest"])//(6*HOUR)==b["audit"]["reviews"]+b["audit"]["unreviewed"],"review count")
            last=b["earliest"]-1
            local=Counter()
            for e in b["events"]:
                typ=e["kind"]
                check(last<e["decision"] and e["decision"]%(6*HOUR)==0 and e["entry"]==e["decision"]+HOUR,"start timing")
                check(e["entry"]<=e["observed"]<b["right"] and e["observed"]%HOUR==0,"observation")
                check(e["observed"]<=e["entry"]+HOUR*b["duration"],"exit after horizon")
                if typ in ("time","stop"):
                    check(value(e["native"],e["ratio"],"standard")[2]==e["net"],"native fee discrepancy")
                    if typ=="time":
                        check(e["observed"]==e["entry"]+HOUR*b["duration"],"horizon")
                    last=e["observed"]
                else:
                    check(typ in ("no_entry","unpriced") and e["ratio"] is None and e["net"] is None,"unsupported event")
                    last=e["decision"] if typ=="no_entry" else b["right"]
                local[typ]+=1
            check(all(local[t]==b["audit"].get(t,0) for t in ("time","stop","no_entry","unpriced")),"archive count")
            counts.update(local)
            phase_books[role]=b
        books[phase]=phase_books
        report[phase]=dict(start=left,exclusive_end=right,roles=len(phase_books),events=sum(counts.values()),
                           gaps=counts["unpriced"],canceled=counts["no_entry"],time=counts["time"],stop=counts["stop"])
    return books,controls,labels,report


def roles_for(books,phase):
    left,right,initial=WINDOWS[phase]
    months=tuple(shift(left,i) for i in range(6))
    check(shift(left,6)==right,"six months")
    scores,choices,sets,examples=[],[],[],[]
    seed=random.Random(202)
    for i,m in enumerate(months):
        prev=shift(m,-1)
        prior=initial if i==0 else phase
        state={r:score(books[prior][r],start(prev),start(m)) for r in ROLES}
        positive=tuple(r for r in ROLES if (state[r]["score"] or 0)>0)
        pick=choose(state)
        check(all(state[r]["score"] is not None for r in ROLES),"unavailable comparison on broad")
        choices.append(pick)
        sets.append(positive or (0,))
        examples.append(seed.choice(positive) if positive else 0)
        for role in ROLES:
            scores.append(dict(group="majors",phase=phase,month=m,source_phase=prior,prior_month=prev,
                               role=role,chosen=int(role==pick),**state[role]))
    return months,tuple(choices),tuple(examples),tuple(sets),scores


def _summarize_months(months,roles,orders,actions_by_month,loss):
    result=[]
    balance=free=CAPITAL
    for m,role in zip(months,roles,strict=True):
        left,right=start(m),start(shift(m,1))
        closed=[o for o in orders if o["net"] is not None and left<=o["observed"]<right]
        opened=[o for o in orders if left<=o["entry"]<right]
        remaining=[o for o in orders if o["entry"]<right and (o["kind"]=="unpriced" or o["observed"]>=right)]
        hours=0
        for o in orders:
            end=o["observed"]+(0 if o["kind"]=="unpriced" else HOUR)
            hours+=max(0,min(end,right)-max(o["entry"],left))//HOUR
        before=balance
        paid=sum(o["debit"] for o in opened)
        received=sum(o["receipt"] for o in closed)
        net=sum(o["net"] for o in closed)
        balance+=net
        free+=received-paid
        assert len(remaining)<=1 and balance==free+sum(o["debit"] for o in remaining)
        unresolved=loss is not None and loss["time"]<right
        status="unknown" if unresolved else "gain" if net>0 else "loss" if net<0 else "flat"
        result.append(dict(month=m,role=role,status=status,
            opening_settled=None if loss and loss["time"]<left else before,
            purchases=len(opened),sales=len(closed),known_net=net,net=None if unresolved else net,
            ending_settled=None if unresolved else balance,available=None if unresolved else free,debits=paid,receipts=received,
            open_at_end=len(remaining),carried_role=remaining[0]["role"] if remaining else None,
            from_prior_month=sum(o["entry"]<left for o in closed),exposed_hours=hours,
            blocked=actions_by_month[m]["limit"]+actions_by_month[m]["minimum"]))
    return result


def simulate(books,months,roles,sizing,cost,trace=True):
    """One funding path. Only the entry role can determine an outstanding lot's outcome."""
    check(len(months)==len(roles)>0 and all(shift(months[0],i)==m for i,m in enumerate(months)),"months")
    left,right=start(months[0]),start(shift(months[-1],1))
    check(sizing in SIZES and cost in COSTS,"case")
    by_time={}
    censored={}
    for role in set(roles)-{0}:
        check(role in books,"missing calendar")
        b=books[role]
        if b.get("earliest",left)>left or b.get("right",right)<right:
            raise ValueError("missing required history")
        for e in b["events"]:
            t=e["decision"]
            check((role,t) not in by_time and role not in censored,"ambiguous source schedule")
            check(t%(6*HOUR)==0 and t+HOUR==e["entry"]<=e["observed"]<b.get("right",right),"time")
            by_time[role,t]=e
            if e["kind"]=="unpriced":
                censored[role]=e["observed"]
    fee=COSTS[cost][1]
    balance=free=peak=CAPITAL
    draw=0
    pct=0
    pending=loss=None
    orders,reviews=[],[]
    activity=Counter()
    actions_by_month={m:Counter() for m in months}
    scheduled=0

    def settle(ts):
        nonlocal pending,loss,balance,free,peak,draw,pct
        if pending is None or loss is not None or pending["observed"]>=ts:
            return
        o=orders[-1]
        o.update(kind=pending["kind"],observed=pending["observed"])
        if o["kind"]=="unpriced":
            loss=dict(kind="open_position",time=o["observed"],role=o["role"],
                      symbol=o["symbol"],entry=o["entry"],stake=o["stake"])
            return
        check(o["kind"] in ("time","stop"),"missing outcome")
        gross,credit,net=value(o["stake"],pending["ratio"],cost)
        receipt=credit-fee
        free+=receipt
        balance+=net
        assert balance==free>=0 and net==receipt-o["debit"]
        o.update(ratio=pending["ratio"],gross=gross,fees=gross-net,credit=credit,receipt=receipt,
                 net=net,settled_after=balance)
        peak=max(peak,balance)
        draw=max(draw,peak-balance)
        pct=max(pct,100*(peak-balance)/peak)
        pending=None

    for month,role in zip(months,roles,strict=True):
        for t in range(start(month),start(shift(month,1)),6*HOUR):
            settle(t)
            event=by_time.get((role,t))
            unavailable=role in censored and censored[role]+HOUR<=t
            scheduled+=int(event is not None)
            held_role=orders[-1]["role"] if pending is not None else None
            prior=None if loss else balance
            before=None if loss else free
            requested=None
            if loss is not None:
                action="halted"
            elif role==0:
                action="cash"
            elif pending is not None:
                action="overlap" if event else "occupied"
            elif unavailable:
                action="censored"
                loss=dict(kind="source_censored",time=t,role=role,original_gap=censored[role])
            elif event is None:
                action="no_start"
            else:
                action,requested=admit(balance,free,sizing,cost)
                if action=="allow":
                    if event["kind"]=="no_entry":
                        action="no_entry"
                    else:
                        action="bought"
                        pending=event
                        debit=requested+fee
                        free-=debit
                        assert free>=fee and free+debit==balance
                        orders.append(dict(role=role,decision=t,symbol=event["symbol"],entry=event["entry"],
                            observed=None,kind=None,stake=requested,settled_before=balance,fee=fee,
                            debit=debit,available_open=free,ratio=None,gross=None,fees=None,credit=None,
                            receipt=None,net=None,settled_after=None))
            activity[action]+=1
            actions_by_month[month][action]+=1
            if trace:
                reviews.append(dict(month=month,decision=t,role=role,scheduled=int(event is not None),
                    symbol=event["symbol"] if event else None,held_role=held_role,
                    source_unavailable=int(unavailable),prior_settled=prior,free_before=before,
                    request=requested,action=action))
    settle(right)
    check(pending is None or (loss and loss["kind"]=="open_position"),"unpriced position at schedule end")
    assert all(a["observed"]<b["decision"] for a,b in zip(orders,orders[1:]))
    closed=[o for o in orders if o["net"] is not None]
    paid=sum(o["debit"] for o in orders)
    receipts=sum(o["receipt"] for o in closed)
    gross=sum(o["gross"] for o in closed)
    fees=sum(o["fees"] for o in closed)
    assert CAPITAL+receipts-paid==free
    assert balance==CAPITAL+gross-fees==CAPITAL+sum(o["net"] for o in closed)
    assert loss or balance==free
    by_name=Counter()
    for o in closed:
        by_name[o["symbol"]]+=o["net"]
    reports=_summarize_months(months,roles,orders,actions_by_month,loss)
    assert sum(r["known_net"] for r in reports)==balance-CAPITAL
    changes=list(zip(roles,roles[1:]))
    states=Counter(r["status"] for r in reports)
    summary=dict(complete=loss is None,final=None if loss else balance,net=None if loss else balance-CAPITAL,
        booked=balance-CAPITAL,available=free,unresolved=loss,missing=len(orders)-len(closed),
        source_censored=activity["censored"],outside_after_reserve=free-(fee if pending else 0),
        paid=paid,closed_credits=receipts,gross=gross,fees=fees,purchases=len(orders),sales=len(closed),
        wins=sum(o["net"]>0 for o in closed),stop_sales=sum(o["kind"]=="stop" for o in closed),
        stake_min=min((o["stake"] for o in orders),default=None),stake_max=max((o["stake"] for o in orders),default=None),
        stakes_above_62=sum(o["stake"]>FIXED for o in orders),stakes_below_62=sum(o["stake"]<FIXED for o in orders),
        stake_total=sum(o["stake"] for o in orders),count_by_asset=dict(Counter(o["symbol"] for o in closed)),
        per_asset=dict(by_name),distinct=len(by_name),reviews=sum(activity.values()),actions=dict(activity),
        scheduled=scheduled,rejected=activity["minimum"]+activity["limit"],peak=peak,drawdown=draw,drawdown_pct=round(pct,9),
        without_best=None if loss else balance-CAPITAL-max([0]+[o["net"] for o in closed]),
        without_asset=None if loss else balance-CAPITAL-max([0]+list(by_name.values())),
        without_month=None if loss else balance-CAPITAL-max([0]+[r["known_net"] for r in reports]),
        winning_months=states["gain"],losing_months=states["loss"],flat_months=states["flat"],unknown_months=states["unknown"],
        exposed_hours=sum(r["exposed_hours"] for r in reports),span_hours=(right-left)//HOUR,
        cross_month_sales=sum(r["from_prior_month"] for r in reports),cash_months=roles.count(0),
        switches=sum(a!=b for a,b in changes),direct_switches=sum(a!=b and 0 not in (a,b) for a,b in changes),
        to_cash=sum(a!=0 and b==0 for a,b in changes),from_cash=sum(a==0 and b!=0 for a,b in changes))
    return summary,orders,reviews,reports
