"""Match the separately sealed display summary and its component values to dashboard data."""
import argparse
import json
import sys
from collections import Counter,defaultdict
from datetime import timedelta
from decimal import Decimal as D
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import summarize as s

PIN="6ec1992e9c9d92362dee09b94338313d1de6f556a304601a500871ad42571fd0"
SUMMARY="ebb7c1a289e6aeb7a09164499c05b3b6bab4efc974eda815466430b4f4517d4c"
PROGRAM="c6d03416eeee0f551c8395f20d5a72a38e049ae5383a877ee27e4c1fd4e3e707"


def unique(pairs):
    assert len(pairs)==len(dict(pairs)),"duplicate key"
    return dict(pairs)


def months(period,ledger):
    start,end,_=s.PERIODS[period]
    days=Counter((start+timedelta(days=i)).isoformat()[:7] for i in range((end-start).days+1))
    series=defaultdict(list)
    for x in ledger:
        series[x["exit"][:7]].append(D(x["net"]))
    return [(k,days[k]!=s.calendar.monthrange(*map(int,k.split("-")))[1],len(series[k]),sum(series[k]))
            for k in days]


def extrema(ledger):
    # Running totals give an additional check on every window's extrema.
    sums=[D(0)]
    profits=[]
    by_coin=Counter()
    outcomes=[]
    for i,x in enumerate(ledger):
        net=D(x["credit"])-D(x["debit"])
        profits.append(net)
        sums.append(sums[-1]+net)
        by_coin[x["symbol"]]+=net
        if i>=100:
            by_coin[ledger[i-100]["symbol"]]-=profits[i-100]
        if i>=99:
            current=sums[-1]-sums[-101]
            outcomes.append((current,current-max(D(0),max(profits[-100:])),
                             current-max(D(0),max(by_coin.values()))))
    return [(min(col),max(col),sum(v>0 for v in col)) for col in zip(*outcomes)]


def verify(pin):
    assert s.digest((HERE/"Summary.csv").read_bytes())==SUMMARY
    assert s.digest((HERE/"summarize.py").read_bytes())==PROGRAM
    s.test()
    expected=s.calculate()
    frozen={tuple(r[k] for k in ("method","period","micro")):r
            for r in s.rows("evidence/round18/Summary.csv")}
    assert set(expected)==set(frozen)
    ledgers=defaultdict(list)
    for k,tx in s.retained("Sales.csv"):
        ledgers[k].append(tx)
    source=(s.BASE/"proof/Evidence.json").read_bytes()
    assert s.digest(source)==pin
    details=json.loads(source,object_pairs_hook=unique,parse_float=D)["details"]
    assert set(details)==set(s.METHODS)
    nulled,dates,ranges=[],0,0
    for k,r in expected.items():
        name,period,micro=k
        for field,value in r.items():
            assert frozen[k][field]==(format(value,"f") if isinstance(value,D) else
                                      "" if value is None else str(value)),(k,field)
        view=details[name][period][micro]
        m=view["monthly"]
        assert m["count"]==r["complete"] and m["wins"]==r["positive_months"],k
        assert D(m["total"])==r["complete_net"] and m["bestMonth"]==r["best_month"],k
        assert D(m["bestNet"])==r["best_net"] and D(m["excluding"])==r["cash_no_month"],k
        observed=[(t["month"],t["partial"],t["sales"],D(t["net"])) for t in m["months"]]
        assert observed==months(period,ledgers[k]),k
        assert sum(t[2] for t in observed)==r["sales"] and 8+sum(t[3] for t in observed)==r["cash"],k
        dates+=len(observed)
        h=view["hundred"]
        if r["windows"] is None:
            assert r["sales"]<100 and h["count"]==0 and h["outcomes"] is None,k
            nulled.append(k)
            continue
        assert h["count"]==r["windows"] and len(h["outcomes"])==3,k
        assert [x["positive"] for x in h["outcomes"]]==[r[f] for f in s.GROUPS[1:]],k
        assert [(D(x["worst"]),D(x["highest"]),x["positive"]) for x in h["outcomes"]]==extrema(ledgers[k]),k
        ranges+=3
    assert len(nulled)==20 and all(k in nulled for k in expected if k[1]=="recent")
    print("Verified",len(expected),"accounts,",dates,"UTC month rows,",ranges,"window result ranges")
    print("Correct null outcomes",len(nulled), "including",[k for k in nulled if k[1]!="recent"])
    print("Proof SHA-256",pin)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sha256",default=PIN)
    verify(parser.parse_args().sha256)
