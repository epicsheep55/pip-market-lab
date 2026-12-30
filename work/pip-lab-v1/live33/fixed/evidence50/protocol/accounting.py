"""Fictional accounting after independent review. No transport, clock, reader or approval."""
from collections import Counter
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
schedule = run_path(str(HERE/"controls/schedule.py"))["schedule"]
HEAD = {"method","bps","amount","event"}
BODY = {"batch_us","pair_us","review_us","fresh_now","minimum","exact_lot","checks_ok"}
FAIL = {"entry_refused","sale_refused","aborted","unsupported","invalid"}
GROUP = ("success","failure","late","missing")


def classify(pos,row,result):
    # The first refusal does not need a sale amount or any later evidence.
    if result is None:
        return "missing","absent"
    if type(result) is not dict or not HEAD<=set(result):
        return "missing","incomplete"
    for key,value in (("method",pos["method"]),("bps",pos["bps"]),("amount",row["amount"])):
        if type(result[key])!=type(value) or result[key]!=value:
            return "failure","substitution"
    kind=result["event"]
    if kind in FAIL:
        return "failure",kind
    if kind in ("expired","timeout"):
        return "late",kind
    if kind!="pair" or set(result)!=HEAD|BODY or any(result[k] is None for k in BODY):
        return "missing","unconfirmed"
    if (any(type(result[k]) is not int or result[k]<0 for k in ("pair_us","batch_us","review_us","minimum"))
            or result["pair_us"]>min(result["batch_us"],result["review_us"])
            or any(type(result[k]) is not bool for k in ("fresh_now","exact_lot","checks_ok"))):
        return "failure","invalid"
    if result["batch_us"]>=20_000_000 or result["pair_us"]>12_000_000 or result["review_us"]>60_000_000:
        return "late","clock"
    if result["pair_us"]<2_100_000 or not result["exact_lot"] or not result["checks_ok"] or not result["minimum"]:
        return "failure","invalid"
    return "success","current" if result["fresh_now"] else "expired_after_review"


def table(cycles,reports):
    positions=schedule(cycles)
    if type(reports) is not dict or any(type(k) is not tuple or len(k)!=2 or
            any(type(x) is not int or x<1 for x in k) for k in reports):
        raise ValueError("Only fictional position and slot indices")
    left=set(reports)
    rounds=[]
    for r in range(1,4):
        bins={}
        statuses=[]
        for p in positions[4*r-4:4*r]:
            counts=Counter(x["state"] for x in p["rows"])
            statuses.append(dict(position=p["position"],arm=p["arm"],state=p["state"],
                                 rows=dict(counts),empty=not counts and p["state"]=="skipped"))
            for x in p["rows"]:
                if x["state"]!="assigned":
                    continue
                if not 500000<=x["amount"]<=1000000 or x["amount"]%10000:
                    raise ValueError("undeclared comparison size")
                idx=(p["position"],x["slot"])
                left.discard(idx)
                result=reports.get(idx)
                outcome,why=classify(p,x,result)
                bins.setdefault((p["arm"],x["amount"]),[]).append(
                    dict(position=idx[0],slot=idx[1],status=outcome,reason=why,
                         gross_ratio=[result["minimum"],x["amount"]] if outcome=="success" else None))
        groups=[]
        for amount in sorted({500000}|{k[1] for k in bins}):
            for arm in "AB":
                rows=bins.get((arm,amount),[])
                cnt=Counter(x["status"] for x in rows)
                groups.append(dict(arm=arm,amount=amount,assigned=len(rows),
                    counts={k:cnt[k] for k in GROUP},availability=[cnt["success"],len(rows)] if rows else None,
                    still_fresh=sum(x["reason"]=="current" for x in rows),decisions=rows))
        rounds.append(dict(round=r,positions=statuses,groups=groups))
    if left:
        raise ValueError("unassigned report")
    return rounds


def proof():
    """Mirror the independent denominator challenge. All invented numbers."""
    cases=[dict(position=i,rows=[dict(slot=1,coin=i,pool=100+i,amount=500000 if i<=10 else 820000,
                   selected=True,started=False,preflight=True)]) for i in range(1,13)]
    reports={}
    for pos in schedule(cases):
        i=pos["position"]
        if i==10:
            continue
        amount=pos["rows"][0]["amount"]
        record=dict(method=pos["method"],bps=pos["bps"],amount=amount,event="pair")
        if i in (9,12):
            record.update(event="entry_refused")
        else:
            record.update(pair_us=12_000_000,batch_us=20_000_000 if i in (5,8) else 19_999_999,
                          review_us=60_000_000,checks_ok=True,exact_lot=True,fresh_now=i!=4,
                          minimum=amount-10000)
        if i==6:
            record.update(method="build",bps=75)
        reports[i,1]=record
    rounds=table(cases,reports)
    bad=reports[1,1]
    for changes,expected in [({"pair_us":12_000_001},"late"),({"batch_us":20_000_000},"late"),
            ({"review_us":60_000_001},"late"),({"review_us":True},"failure"),({"checks_ok":None},"missing"),
            ({"exact_lot":False},"failure"),({"minimum":0},"failure"),({"amount":820000},"failure"),
            ({"bps":75},"failure"),({"fresh_now":False},"success")]:
        result=table(cases,reports|{(1,1):bad|changes})[0]["groups"][0]["decisions"][0]
        assert result["status"]==expected
    assert rounds[0]["groups"][0]["still_fresh"]==1 and rounds[0]["groups"][0]["availability"]==[2,2]
    assert rounds[2]["groups"][1]["availability"]==[0,1]
    assert table([dict(position=i,rows=[]) for i in range(1,13)],{})[0]["groups"][1]["availability"] is None
    try:
        table(cases,reports|{(1,2):bad})
    except ValueError:
        pass
    else:
        raise AssertionError("replacement case")
    return rounds
