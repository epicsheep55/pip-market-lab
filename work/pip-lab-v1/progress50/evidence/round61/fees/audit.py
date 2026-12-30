"""Within-feed fee comparisons of already recorded PIP-426 decisions only."""
from datetime import datetime, timedelta
from decimal import Decimal as D, localcontext
from itertools import product

PAIRS = tuple(product(("full","restart"), ("kucoin","binance")))
CASES = {(*p,fee) for p in PAIRS for fee in ("0","200")}
START = {"full":"2025-08-01T00:00Z", "restart":"2026-08-01T00:00Z"}
END = datetime.fromisoformat("2026-12-01T00:00Z")
HOUR = timedelta(hours=1)


def _check(ok, why):
    if not ok:
        raise ValueError(why)


def _case(row):
    key = row["window"],row["feed"],row["micro"]
    _check(key in CASES, "Unknown case")
    return key


def _keys(row):
    choice = row["decision"],row["symbol"]
    path = choice+(row["entry"],row["exit"],row["reason"])
    units,buy,sell,debit,credit,net = (D(row[k]) for k in ("units","buy","sell","debit","credit","net"))
    _check(all(x.is_finite() for x in (units,buy,sell,debit,credit,net))
           and min(units,buy,sell,debit,credit)>0 and credit-debit==net, "Invalid recorded flow")
    closed = path+(units,)
    priced = closed+(buy,sell)
    return dict(choice=choice, path=path, purchased_lot=choice+(units,), closed_lot=closed,
                priced_lot=priced, cash_flow=priced+(debit,credit,net))


def _index(sales, reviews, accounts, agreement):
    _check(agreement["study"]=="PIP-426" and agreement["missing"]==agreement["unresolved"]==0
           and agreement["entry_delay_hours"]==1 and agreement["hold_hours"]==72, "Different study")
    _check(agreement["verified"] == dict(Accounts=len(accounts),Reviews=len(reviews),Sales=len(sales))
           == dict(Accounts=8,Reviews=9744,Sales=420), "Incomplete verified tables")
    summary = {_case(r):r for r in accounts}
    _check(summary.keys()==CASES, "Missing or duplicate account")
    slots, lots = ({k:{} for k in CASES} for _ in range(2))
    for r in reviews:
        k = _case(r)
        d = r["decision"]
        planned = datetime.fromisoformat(START[k[0]]) + 6*HOUR*len(slots[k])
        _check(d == planned.strftime("%Y-%m-%dT%H:%MZ") and planned<END, "Review out of sequence")
        _check(r["status"] in ("blank","busy","late","close","open","bought")
               and (r["status"]=="blank")== (not r["symbol"]), "Invalid review status")
        slots[k][d] = r["status"],r["symbol"]
    cash = {k:D(8) for k in CASES}
    previous = {k:"" for k in CASES}
    for r in sales:
        k = _case(r)
        d = r["decision"]
        _check(slots[k].get(d)==("bought",r["symbol"]) and d>previous[k], "Wrong or duplicate funded choice")
        entry,exit_at = (datetime.fromisoformat(r[k]) for k in ("entry","exit"))
        _check(entry==datetime.fromisoformat(d)+HOUR and entry<=exit_at<END and
               ((r["reason"]=="time" and exit_at==entry+72*HOUR)
                or (r["reason"]=="stop" and exit_at<entry+72*HOUR)), "Invalid holding path")
        previous[k] = r["exit"]
        lots[k][d] = _keys(r)
        cash[k] += D(r["net"])
        _check(cash[k]==D(r["settled"]), "Bad settlement")
    for k,a in summary.items():
        _check(len(slots[k])*6*HOUR==END-datetime.fromisoformat(START[k[0]]), "Incomplete review calendar")
        _check([d for d,s in slots[k].items() if s[0]=="bought"]==list(lots[k])
               and len(lots[k])==int(a["sales"])>0, "Incomplete or invented sale")
        _check(cash[k]==D(a["cash"])==D(a["remaining_cash"]) and a["missing"]==a["unresolved"]=="0"
               and D(a["outstanding_debit"])==0 and not a["problem"], "Unresolved account")
    return slots,lots


def _compare(left,right,a,b):
    _check(list(left)==list(right),"Unaligned review clocks")
    def first(test):
        return next((d for d in left if test(d)),None)
    first_diff = dict(review=first(lambda d:left[d]!=right[d]),
                      status=first(lambda d:left[d][0]!=right[d][0]),
                      symbol=first(lambda d:left[d][1]!=right[d][1]))
    counts = {}
    for level in ("choice","path","purchased_lot","closed_lot","priced_lot","cash_flow"):
        x,y = ({v[level] for v in rows.values()} for rows in (a,b))
        counts[level] = dict(common=len(x&y),only_0=len(x-y),only_200=len(y-x))
        first_diff[level] = first(lambda d:a.get(d,{}).get(level)!=b.get(d,{}).get(level))
    # Component differences concern a shared choice. A different lot alone is not a price change.
    for label,field,part in (("units","purchased_lot",-1),("price","priced_lot",slice(-2,None)),
                             ("net","cash_flow",-1)):
        first_diff[label] = first(lambda d:d in a and d in b and a[d]["choice"]==b[d]["choice"]
                                  and a[d][field][part]!=b[d][field][part])
    return dict(first_review=next(iter(left)), reviews_per_fee=len(left),
                first_funded_decision={f:next(iter(t)) for f,t in (("0",a),("200",b))},
                first_sale={f:next(iter(t.values()))["path"][3] for f,t in (("0",a),("200",b))},
                counts=counts,first_difference=first_diff)


def proof(sales,reviews,accounts,agreement):
    with localcontext() as ctx:
        ctx.prec = 50
        slots,lots = _index(sales,reviews,accounts,agreement)
        pairs = {}
        for p in PAIRS:
            zero, extra = (*p,"0"), (*p,"200")
            pairs["|".join(p)] = _compare(slots[zero],slots[extra],lots[zero],lots[extra])
    return dict(comparisons=pairs, fee_micro_usd_per_side=[0,200],
                scope="First differences use decision UTC. Units, price and net compare common choices. Flows omit cumulative cash. Overlapping historical periods add no unseen evidence.")
