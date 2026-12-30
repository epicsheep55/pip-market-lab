"""Vary the effective all-in cap only. Keep the original clock and nominations."""
from collections import Counter
import csv
from datetime import UTC, datetime
from decimal import Decimal as D, getcontext
from io import StringIO
from runpy import run_path

COINS = ("BNB","BTC","ETH","SOL","TAO","XRP","ZEC")
CAPS = (62,80,82)
FEES = (0,200)
FIRST = int(datetime(2025,8,1,tzinfo=UTC).timestamp())
LAST = int(datetime(2026,12,1,tzinfo=UTC).timestamp())
DATES = tuple(range(FIRST,LAST,21600))


def utc(epoch):
    return datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%dT%H:%MZ")


def controls():
    # Existing caps at fixed $8, and a hypothetical change to the effective cap.
    cash = D(8)
    tenth = cash/10
    assert min(tenth,D(".62"),D(".82")) == D(".62")
    assert min(tenth,D(".80")) == min(tenth,D(".82")) == D(".80")
    assert D(".82") > tenth
    assert len(DATES)==1948 and utc(DATES[-1]) == "2026-11-30T18:00Z"
    return 4


def limits(mods,rules):
    """Check each new whole-cent endpoint and both excluded neighbors."""
    out=[]
    count=0
    for symbol,rule in rules.items():
        for extra in FEES:
            for cap in CAPS[1:]:
                intervals=mods["range_room"]["intervals"](rule,extra,cap)
                assert intervals
                previous=0
                for lo,hi in intervals:
                    assert 0 < lo <= hi and (not previous or lo > previous+1)
                    previous=hi
                    for c,expected in ((lo-1,False),(lo,True),((lo+hi)//2,True),(hi,True),(hi+1,False)):
                        if c<=0:
                            continue
                        p=D(c)/100
                        direct=mods["reversal"]["evaluate"](p,rule,extra,cap)
                        least=mods["impulse"]["minimum"](p,rule,extra)
                        assert (direct["status"]=="ok")==expected
                        assert (least is not None and least["first_cent"]<=cap)==expected
                        count+=1
                out.append(dict(symbol=symbol,extra_micro=extra,cap=cap,inclusive_cent_bands=intervals))
    return out,count


def size_one(mods,price,rule,extra,baseline):
    least=mods["impulse"]["minimum"](price,rule,extra)
    if least is None:
        result=dict(n=None,gross=None,minimum=None,first_cent=None)
    else:
        result={k:least[k] for k in ("n","gross","minimum","first_cent")}
        assert D(result["first_cent"]-1)/100 < result["minimum"] <= D(result["first_cent"])/100
        assert result["gross"] >= D(".42")
        assert result["minimum"] == result["gross"]*D("1.001")+D(extra)/1_000_000
    result["fit62"]=baseline
    why={}
    for cap in CAPS[1:]:
        ticket=mods["reversal"]["evaluate"](price,rule,extra,cap)
        passed=ticket["status"]=="ok"
        result[f"fit{cap}"]=passed
        if not passed:
            why[cap]=ticket["status"]
        else:
            assert ticket["n"]>=least["n"] and least["minimum"]<=ticket["debit"]<=D(cap)/100
    # With these observed prices and maxima the largest policy and the
    # least-quantity test should agree. Refuse to silently drop a reversal.
    for cap in CAPS:
        feasible=least is not None and result["first_cent"]<=cap
        assert result[f"fit{cap}"] == feasible, (price,rule,cap,extra,result,why)
    return result,why


def summarize(rows):
    a,b,c=([r[f"fit{cap}"] for r in rows] for cap in CAPS)
    def add(old,new):
        return sum(y and not x for x,y in zip(old,new))
    change=dict(cases=len(rows),fit62=sum(a),fit80=sum(b),fit82=sum(c),
                blocked62=len(rows)-sum(a),gained80=add(a,b),gained82=add(a,c),
                further82=add(b,c),lost80=add(b,a),lost82=add(c,a),lost_after80=add(c,b),
                still_blocked82=sum(not x and not y for x,y in zip(a,c)))
    assert change["fit62"]+change["gained80"]-change["lost80"]==change["fit80"]
    assert change["fit80"]+change["further82"]-change["lost_after80"]==change["fit82"]
    assert change["fit62"]+change["gained82"]-change["lost82"]==change["fit82"]
    return change


def subsets(rows):
    for scope in ("all","nominated"):
        subset=rows if scope=="all" else [r for r in rows if r["nominated"]]
        yield scope,"ALL",subset
        for symbol in COINS:
            yield scope,symbol,[r for r in subset if r["symbol"]==symbol]


def csvbytes(rows):
    stream=StringIO(newline="")
    writer=csv.DictWriter(stream,fieldnames=tuple(rows[0]),lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("ascii")


def archives(lab,mods,prior):
    getcontext().prec=55
    assert prior["symbol_feed_times"] == 27_272 and prior["fee_comparisons"] == 54_544
    rules={s:{k:D(x) for k,x in prior["rules"][s].items()} for s in COINS}
    bands,points=limits(mods,rules)
    nominees=mods["breadth"]["load"](lab)
    counts,minimums,clocks,charges,reasons=[],[],{},{},{}
    tests=0
    old=lab/"progress50/costs/round39"
    for feed,reader in (("kucoin","impulse/kucoin.py"),("binance","reversal/binance.py")):
        tape=run_path(str(old/reader))["load"](lab)
        assert set(tape)==set(COINS) and set(nominees[feed])==set(DATES)
        by_fee={e:[] for e in FEES}
        for extra in FEES:
            records=by_fee[extra]
            groups={}
            for sym in COINS:
                rule=rules[sym]
                prices=tape[sym]
                base=mods["churn"]["baseline"](prior,feed,sym,extra,prices)
                assert set(base)==set(DATES) and all(type(flag)is bool for flag in base.values())
                failures={cap:Counter() for cap in CAPS[1:]}
                for t in DATES:
                    p=prices[t]
                    lot,why=size_one(mods,p,rule,extra,base[t])
                    row=dict(decision=t,symbol=sym,nominated=nominees[feed][t]==sym,**lot)
                    checks=mods["critic"]["challenge"](p,rule,extra,row.copy())
                    assert type(checks) is int and checks>0
                    tests+=checks
                    for cap,status in why.items():
                        failures[cap][status]+=1
                    records.append(row)
                groups[sym]=failures
            # Preserve feed and clock before pairing any two fee variants.
            records.sort(key=lambda r:(r["decision"],r["symbol"]))
            assert len(records)==13636
            assert sum(r["nominated"] for r in records)==sum(bool(s) for s in nominees[feed].values())
            identity=f"{feed}/{extra}"
            clocks[identity]=mods["separation"]["summarize"](records)
            reasons[identity]=groups
            for scope,symbol,selected in subsets(records):
                stats=summarize(selected)
                dist=mods["distance"]["describe"](selected)
                assert dist["blocked"]==stats["blocked62"]
                assert dist["no_lot"]+dist["finite"]==stats["blocked62"]
                if symbol!="ALL":
                    for cap in CAPS[1:]:
                        if scope=="all":
                            assert sum(groups[symbol][cap].values())==len(selected)-stats[f"fit{cap}"]
                counts.append(dict(feed=feed,extra_micro=extra,scope=scope,symbol=symbol,**stats,**dist))
        charges[feed]=mods["efficiency"]["compare"](by_fee[0],by_fee[200])
        for a,b in zip(by_fee[0],by_fee[200],strict=True):
            assert all(a[k]==b[k] for k in ("decision","symbol","nominated","gross","n"))
            minimums.append(dict(feed=feed,utc=utc(a["decision"]),symbol=a["symbol"],
                                 nominated=int(a["nominated"]),least_steps=a["n"],gross_usd=a["gross"],
                                 all_in_usd=a["minimum"],first_cents=a["first_cent"],
                                 all_in_extra_usd=b["minimum"],first_extra_cents=b["first_cent"]))
        del tape
    assert len(minimums)==27_272 and len(counts)==64
    result=dict(checks=tests,checked_minima=2*len(minimums),higher_cap_tests=4*len(minimums),
                clock_counts=clocks,cost_counts=charges,refusals=reasons,
                new_price_intervals=bands,endpoint_checks=points,aggregates=counts)
    return result,{"Counts.csv":csvbytes(counts),"Minimums.csv":csvbytes(minimums)}
