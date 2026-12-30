"""Only the locked, closed 24-start release and its recorded comparison tables.

This is a post hoc arithmetic decomposition, not a fresh return test. All
leader and reference sets stay fixed. The sole new quantities are derived
averages, descriptive case counts, and simple bid/ask accounting.
"""
from collections import Counter,defaultdict
from fractions import Fraction as F
from pathlib import Path
import hashlib
import json

SOURCE="c2a1c304e53d3598f10c0c45f3066e91b0da6732ed50fb1416abbeeaec4cd0ab"
COMPS=("cash","rank","multiRank","random","clearedMean")
PAD=F(499,500)


def mean(xs):
    xs=list(xs)
    return sum(xs,F())/len(xs) if xs else None


def describe(xs):
    # items = (start,value). No imputed zero for an empty start.
    times=defaultdict(list)
    for idx,z in xs:
        times[idx].append(z)
    return dict(starts=len(times),rows=sum(map(len,times.values())),
                value=mean(mean(y) for y in times.values()))


def read():
    raw=(Path(__file__).resolve().parent.parent/"architecture"/"handoffs"/"public-24.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest()==SOURCE
    x=json.loads(raw,parse_float=F)
    assert x["starts"]==24 and x["observed"]==x["expected_observations"]==48
    rows={k:{} for k in COMPS}
    summaries={r["comparison"]:r for r in x["comparisons"]}
    for v in x["records"]:
        name=v["comparison"]
        if name not in COMPS:
            continue
        key=(v["slot"],v["category"],v["quote"],v["asset"])
        assert 0<=key[0]<24 and key not in rows[name]
        assert v["status"]=="priced"
        assert v["minimum"]>F("0.82")
        rows[name][key]=v
    assert len(rows["cash"])==65
    assert all(set(rows[k])==set(rows["cash"]) for k in COMPS if k!="multiRank")
    assert set(rows["multiRank"])=={k for k,v in rows["rank"].items()if v["count"]>1}
    for label,group in rows.items():
        z=describe((k[0],r["net"])for k,r in group.items())
        source=summaries[label]
        assert (z["rows"],24-z["starts"])==(source["paired"],source["empty"])
        assert abs(z["value"]-source["net"])<F(1,10**9)
    return rows


def attribution(rows):
    values=defaultdict(list)
    counts=Counter()
    random_expected=F()
    for key,cash in rows["cash"].items():
        i=key[0]
        p,c,r=(rows[tag][key]for tag in ("rank","clearedMean","random"))
        for rec in (p,c,r):
            assert all(rec[k]==cash[k]for k in ("ask","bid","later_bid","yes"))
        j,k=p["count"],c["count"]
        passing=set(p["peers"].split())
        cleared=set(c["peers"].split())
        assert len(passing)==j and len(cleared)==k
        assert key[3]in passing and passing<=cleared and r["peers"]in cleared
        assert (r["peers"]==key[3])==r["self_draw"]
        if k==1:
            counts["single_cleared"]+=1
            assert r["self_draw"] and c["net"]==0
        if j==1:
            counts["single_passing"]+=1
            assert p["net"]==0
        if r["self_draw"]:
            counts["random_self"]+=1
            counts["self_and_one_passing"]+=int(j==1)
            assert r["net"]==0
        random_expected+=F(1,k)
        if j>1:
            assert p["net"]==rows["multiRank"][key]["net"]
            values["leader_minus_other_passers"].append((i,p["net"]*j/(j-1)))
        group_gap=c["net"]-p["net"]
        if k>j:
            values["passing_minus_below_threshold"].append((i,group_gap*k/(k-j)))
        else:
            assert group_gap==0
        for label,z in (
            ("leader",cash["net"]),("passing",cash["net"]-p["net"]),
            ("cleared",cash["net"]-c["net"]),("drawn",cash["net"]-r["net"]),
            ("leader_minus_passing",p["net"]),("passing_minus_cleared",group_gap),
            ("leader_minus_cleared",c["net"]),("leader_minus_draw",r["net"]),
            ("cleared_minus_draw",r["net"]-c["net"])):
            values[label].append((i,z))
    data={label:describe(items)for label,items in values.items()}
    v=lambda k:data[k]["value"]
    assert v("leader_minus_passing")+v("passing_minus_cleared")==v("leader_minus_cleared")
    assert v("leader_minus_cleared")+v("cleared_minus_draw")==v("leader_minus_draw")
    return dict(families=data,counts=counts,uniform_self_count_expectation=random_expected)


def price(rows):
    records=[]
    for key,v in rows["cash"].items():
        a,b,c=(F(v[k]) for k in ("ask","bid","later_bid"))
        assert a>=b>0 and c>0
        gross=100*(c/a-1)
        drift=100*(c/b-1)
        net=100*(PAD*c/a-1)
        spread=(100+drift)*(1-b/a)
        fee=F(1,5)+gross/500
        assert gross==drift-spread and net==gross-fee
        assert all(abs(x-v[k])<F(1,10**9)for k,x in (("net",net),("gross",gross),("drift",drift)))
        assert key[3].endswith(key[2])
        records.append((key[0],key[3][:-len(key[2])],net,gross,drift,spread,fee))
    def summary(data):
        values=lambda j:describe((r[0],r[j])for r in data)["value"]
        return dict(zip(("net","before_cost","bid_change","spread_effect","allowance_effect"),
                        map(values,range(2,7))))
    out={}
    for label,group in (("first_16",[r for r in records if r[0]<16]),
                        ("last_8",[r for r in records if r[0]>=16]),
                        ("all_24",records)):
        tab=summary(group)
        stamp=dict(rows=len(group),starts=len({r[0]for r in group}),
                   original=tab,positive_net=sum(r[2]>0 for r in group),
                   positive_gross=sum(r[3]>0 for r in group),
                   bid_increases=sum(r[4]>0 for r in group))
        for j,name in enumerate(("start","base")):
            cases=[summary([r for r in group if r[j]!=k])for k in {r[j]for r in group}]
            stamp["without_one_"+name]={field:(min(u[field]for u in cases),max(u[field]for u in cases))
                for field in ("net","before_cost","bid_change")}
        out[label]=stamp
    all_rows=out["all_24"]
    assert all_rows["original"]["bid_change"]<0
    assert all(all_rows["without_one_"+k]["before_cost"][1]<0 for k in ("start","base"))
    assert all_rows["positive_net"]==7
    return out


def run():
    rows=read()
    return dict(benchmark=attribution(rows),components=price(rows))


if __name__=="__main__":
    print(json.dumps(run(),default=float,sort_keys=True))
