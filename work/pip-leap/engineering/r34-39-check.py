"""Independent checks of four released files and their two baseline artifacts.

This program reads six named public handoffs and writes no files. It performs
no inference about source selection, clock trust, omitted rows or execution.
Exact typed comparison is used for retained records. Tolerances are permitted
only when recomputing published percentage values from rounded inputs.
"""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal as D, getcontext
from fractions import Fraction as F
from pathlib import Path
import csv
import hashlib
import io
import json
import re
import unittest

getcontext().prec=80
PINS={
    "tick-01.json": "827184ce52d143769f56f0e04abe10087c827cf9c7cd6681ff9c86bf25d77a03",
    "flags-01.csv": "68017b41431972cf586967c7134fbf3c941176a63f7af4f4c5e4e211310c0ab3",
    "public-05.json": "6dec3bf4969940b80a23119260801964bd582dc2609bbc9e3dd4e0f052f738ed",
    "floors-05.json": "1c0473e10111abd1931e49b4b3e01e80793a470b548932163b6afc6251b82a03",
    "public-04.json": "ed4709251a6c82f3f7564b22e850b6c03eab1bb1ec2b9ef7145dbfa018a5e725",
    "floors-04.json": "a9261708308b969e487f4f422057219e69a797498590860edbd0c517f6b3b09b"
}
ROOT=Path(__file__).resolve().parent.parent/"architecture"/"handoffs"
BALLOTS="MARKET_RISK LIQUIDITY_DATA TURNOVER ACTIVITY DIRECTION RANGE_POSITION VWAP OVEREXTENSION BEST_BID BEST_ASK CHANGE_5M CHANGE_15M".split()
HEADER=("start decision_utc market_utc base quote team yes flag status down_yes_min down_yes_max up_yes_min up_yes_max price tick book_sides eligibility_issue last_only with_daily ask later_bid later_market_utc gross_pct net_pct minimum".split()+BALLOTS)
HIST_KEYS="above assets minimum minimum_rows obs pairs qualifying_pairs slots tiers unknown within within_stress".split()
PERCENT_EPS=D("1e-12")


def need(ok,reason):
    if not ok:
        raise ValueError(str(reason))


def decode(data):
    def pairs(items):
        d={}
        for k,v in items:
            need(k not in d,"repeated JSON key")
            d[k]=v
        return d
    def bad(token):
        raise ValueError("non-finite input")
    return json.loads(data,parse_float=D,parse_constant=bad,object_pairs_hook=pairs)


def load():
    results={}
    for f,h in PINS.items():
        buf=(ROOT/f).read_bytes()
        need(hashlib.sha256(buf).hexdigest()==h,f+" digest")
        s=buf.decode("utf-8-sig")
        results[f]=decode(s) if f.endswith(".json") else s
    return results


def same(a,b):
    """Require equal JSON types, exact decimal values, same ordered arrays."""
    if type(a) is not type(b):
        return False
    if isinstance(a,dict):
        return a.keys()==b.keys() and all(same(a[k],b[k]) for k in a)
    if isinstance(a,list):
        return len(a)==len(b) and all(same(x,y) for x,y in zip(a,b))
    return a==b


def num(v):
    return type(v) in (int,D) and D(v).is_finite()


def count(v):
    return type(v) is int and v>=0


def close(x,y,eps=PERCENT_EPS):
    need(num(x) and num(y) and abs(D(x)-D(y))<=eps,("derived number",x,y))


def mean(seq):
    return sum(seq,D(0))/len(seq) if seq else None


def histogram(g):
    need(set(g)==set(HIST_KEYS),"floor shape")
    for k in set(HIST_KEYS)-{"minimum","tiers"}:
        need(count(g[k]),"floor count "+k)
    need(num(g["minimum"]) and 0<g["assets"]<=g["pairs"]<=g["obs"]<=g["pairs"]*g["slots"],"floor range")
    need(g["obs"]==g["above"]+g["within"]+g["unknown"],"floor partition")
    hist=Counter()
    for row in g["tiers"]:
        need(set(row)=={"minimum","observations"},"tier shape")
        x,w=row["minimum"],row["observations"]
        need(num(x) and x>0 and x not in hist and count(w) and w>0,"tier")
        hist[x]=w
    need(hist and sum(hist.values())==g["obs"]-g["unknown"],"tier coverage")
    need(g["minimum"]==min(hist) and g["minimum_rows"]==hist[min(hist)],"minimum count")
    need(g["within"]==sum(n for x,n in hist.items() if x<=D(".82")),"native threshold")
    # These closed releases report no fits. The stress formula is not inferred.
    need(g["above"]==g["obs"] and g["within_stress"]==g["qualifying_pairs"]==0,"reported no fits")
    return hist


def floors(f,n):
    need(count(f["n"]) and count(f["before_ready"]) and f["n"]==f["before_ready"]==len(f["by_slot"])==n and f["missed"]==[],"floor starts")
    baseline=histogram(f["all"])
    for group,bins in (("slot",f["by_slot"]),("quote",list(f["by_quote"].values())),
                       ("team",list(f["by_team"].values())),("scope",[f["tracking"],f["voting"]])):
        need(sum((histogram(x) for x in bins),Counter())==baseline,group+" tier sum")
        for col in ("obs","above","within","unknown","within_stress"):
            need(sum(x[col] for x in bins)==f["all"][col],group+" "+col)
        if group=="slot":
            need(all(x["slots"]==1 and x["obs"]==x["pairs"]==x["assets"] for x in bins),"slot counts")
        else:
            need(sum(x["pairs"] for x in bins)==f["all"]["pairs"],group+" pairs")
            if group!="quote":
                need(sum(x["assets"] for x in bins)==f["all"]["assets"],group+" assets")
    need(same(f["healthy_voting"],f["voting"]),"reported healthy histograms")
    histogram(f["flagged"])
    need(f["flagged"]["obs"]<=f["voting"]["obs"],"flagged size")
    return baseline


def release_delta(p,q,f,g):
    for k in ("allocation","origin","net_method"):
        need(same(p[k],q[k]),"public metadata")
    need(same(f["code"],g["code"]),"changed floor method")
    for doc,profiles,n in ((p,f,4),(q,g,5)):
        need(all(count(doc[k]) for k in ("observed","expected_observations","starts","fully_cleared")),"row counts")
        need(doc["observed"]==doc["expected_observations"]==len(doc["sources"])==2*n and doc["starts"]==n,"source count")
        need(same(doc["sources"],profiles["sources"]),"source labels")
        need(len(set(doc["sources"]))==len(doc["sources"]) and all(re.fullmatch("[0-9a-f]{64}",h) for h in doc["sources"]),"manifest uniqueness")
    need(same(p["sources"],q["sources"][:8]),"source prefix")
    need(same(p["records"],q["records"][:94]) and len(p["records"])==94,"membership prefix")
    need(same(f["by_slot"],g["by_slot"][:4]),"slot prefix")
    old=floors(f,4)
    new=floors(g,5)
    slot=g["by_slot"][4]
    need(old+histogram(slot)==new,"histogram growth")
    for group in ("by_team","by_quote"):
        need(f[group].keys()==g[group].keys(),"group keys")
        for k in g[group]:
            a,b=f[group][k],g[group][k]
            for name in ("obs","pairs","assets"):
                need(0<=b[name]-a[name]<=b["obs"]-a["obs"],"union growth")
            need(all(histogram(b)[tier]>=w for tier,w in histogram(a).items()),"tier backslide")
    suffix=q["records"][94:]
    need(len(suffix)==21,"suffix length")
    roles={"score10","cash","10vs9","10vs9Nearest","rank","random","clearedMean"}
    grouped={}
    seen={}
    for r in suffix:
        need(r.keys()==p["records"][0].keys(),"suffix fields")
        need(count(r["slot"]) and r["slot"]==4 and count(r["yes"]) and r["yes"]==10 and r["quote"]=="USDT","suffix scope")
        a,c=r["asset"],r["comparison"]
        need({"UNIUSDT":"defi","TAOUSDT":"ai","LTCUSDT":"payments"}.get(a)==r["category"],"category")
        group=grouped.setdefault(a,{})
        need(c in roles and c not in group,"duplicate role")
        group[c]=r
        facts={k:r[k] for k in ("slot","asset","category","quote","ask","bid","later_bid","volume","minimum","yes")}
        need(same(seen.setdefault(a,facts),facts),"shared market values")
        need(all(num(r[k]) and r[k]>0 for k in ("bid","ask","later_bid","volume","minimum")) and r["bid"]<=r["ask"],"book")
        need(r["entry_gate"]==r["resale_gate"]=="too_high" and r["minimum"]==5,"minimum")
        controls=r["peers"].split()
        need(count(r["count"]) and r["count"]==len(controls)==len(set(controls)) and r["self_draw"] is False,"control membership")
        metrics=("gross","net","drift","stress")
        if c in {"10vs9","10vs9Nearest"}:
            need(r["status"]=="no_peer" and not controls and all(r[x] is None for x in metrics),"missing peer")
            continue
        need(r["status"]=="priced" and all(num(r[x]) for x in metrics),"finite priced")
        if c in {"cash","score10"}:
            need(not controls,"unexpected peer")
            a1,b0,b1=map(D,(r["ask"],r["bid"],r["later_bid"]))
            for k,z in zip(metrics,(b1/a1,D(".998")*b1/a1,b1/b0,D(".995")*b1/a1)):
                close(r[k],100*(z-1),D("5.01e-13"))
        else:
            need(bool(controls),"missing control")
            if c=="rank":
                need(controls==[a] and all(r[x]==0 for x in metrics),"singleton")
            if c=="random":
                need(len(controls)==1 and a not in controls,"random peer")
            if c=="clearedMean":
                need(a in controls,"missing focal")
            close(r["net"],r["gross"]*D(".998"))
            close(r["stress"],r["gross"]*D(".995"))
    need(len(grouped)==3 and all(set(v)==roles for v in grouped.values()),"role coverage")
    for doc in (p,q):
        need(len(doc["comparisons"])==len({x["comparison"] for x in doc["comparisons"]})==12,"summary ids")
    before={z["comparison"]:z for z in p["comparisons"]}
    for newrow in q["comparisons"]:
        name=newrow["comparison"]
        oldrow=before[name]
        added=[r for r in suffix if r["comparison"]==name]
        priced=[r for r in added if r["status"]=="priced"]
        need(newrow["paired"]==oldrow["paired"]+len(priced) and newrow["selected"]==oldrow["selected"]+len(added),"coverage change")
        outputs=dict(newrow["outcomes"])
        if priced:
            close(outputs.pop("4"),mean([r["net"] for r in priced]),D("5.51e-12"))
        need(same(outputs,oldrow["outcomes"]),"existing slot outputs")
        vals=list(newrow["outcomes"].values())
        if vals:
            close(newrow["net"],mean(vals),D("5.6e-11"))
        else:
            need(newrow["net"] is None,"empty outcome")
    return {"additional_roles":len(suffix),"priced":sum(x["status"]=="priced" for x in suffix),
            "cash":len(grouped),"floor_rows":slot["obs"],"new_pairs_in_union":g["all"]["pairs"]-f["all"]["pairs"],
            "new_assets_in_union":g["all"]["assets"]-f["all"]["assets"]}


def exact_text(s,signed=False):
    need(type(s) is str and re.fullmatch(("-?" if signed else "")+r"(0|[1-9][0-9]{0,31})(?:\.[0-9]{1,40})?",s),"decimal text")
    return D(s)


def epoch(s):
    need(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z",s,flags=re.ASCII),"UTC format")
    utc=datetime.strptime(s,"%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
    delta=utc-datetime(1970,1,1,tzinfo=timezone.utc)
    return D(delta.days*86400+delta.seconds)+D(delta.microseconds)/1000000


def flags(text):
    rows=csv.reader(io.StringIO(text,newline=""),strict=True)
    need(next(rows,None)==HEADER,"CSV headers")
    by={}
    for record in rows:
        need(len(record)==len(HEADER),"CSV width")
        r=dict(zip(HEADER,record))
        a=r["base"]
        need(a in ("TAO","UNI") and a not in by and r["start"]=="1","flag identity")
        need(r["team"]=={"TAO":"ai","UNI":"defi"}[a] and r["quote"]=="USDT","flag scope")
        need(all(r[k] in ("YES","NO") for k in BALLOTS),"ballot")
        votes=sum(r[k]=="YES" for k in BALLOTS)
        need(votes=={"TAO":11,"UNI":10}[a] and r["flag"]=="YES","flag score")
        need(all(r[k]==str(votes) for k in ("yes","down_yes_min","down_yes_max","up_yes_min","up_yes_max")),"ballot envelope")
        need(r["book_sides"]=="1" and r["eligibility_issue"]=="" and r["status"]==r["last_only"]==r["with_daily"]=="neither","vote state")
        for k in ("price","ask","later_bid","tick","minimum","gross_pct","net_pct"):
            r[k]=exact_text(r[k],signed=k.endswith("_pct"))
        need(r["minimum"]==5 and r["tick"]>0 and all(r[k]>0 and (F(r[k])/F(r["tick"])).denominator==1 for k in ("price","ask","later_bid")),"price grid")
        for k in ("decision_utc","market_utc","later_market_utc"):
            r[k]=epoch(r[k])
        need(r["market_utc"]<=r["decision_utc"]<r["later_market_utc"],"CSV dates")
        close(r["gross_pct"],100*(r["later_bid"]/r["ask"]-1))
        close(r["net_pct"],100*(D(".998")*r["later_bid"]/r["ask"]-1))
        by[a]=r
    need(set(by)=={"TAO","UNI"},"flags coverage")
    return by


def window(anchor,offset,s,r):
    target=anchor+offset
    return num(s) and num(r) and target<=s<=target+90 and s<=r<=target+120


def metric(z,x):
    expected_n=0 if x is None else 1
    need(all(count(z[k]) for k in ("n","positive","ties")),"timing counts")
    need(z["n"]==expected_n and z["positive"]==int(x is not None and x>0) and
         z["ties"]==int(x is not None and x==0),"sign or tie count")
    if x is None:
        need(z["mean"] is None,"empty sample")
    else:
        close(z["mean"],x)
        need((z["mean"]==0)==(x==0),"zero vs rounded")


def tick(packet,csv_data):
    rows=flags(csv_data)
    need(all(count(packet[k]) and packet[k]==1 for k in ("received","scheduled","slots")),"tick starts")
    need(len(packet["timing_rows"])==1,"one timing row")
    r=packet["timing_rows"][0]
    a=rows["TAO"]
    need(count(r["slot"]) and r["slot"]==int(a["start"])-1 and r["base"]=="TAO" and r["team"]==a["team"] and r["quote"]==a["quote"] and r["symbol"]==r["base"]+r["quote"],"scope")
    need(count(r["yes"]) and r["yes"]==max(int(x["yes"]) for x in rows.values())==int(a["yes"]),"selection among displayed")
    d=r["decision"]
    need(num(d) and all(d*1000//1==x["decision_utc"]*1000 for x in rows.values()),"millisecond truncation")
    need(num(r["at"]) and r["at"]==a["market_utc"]<=d,"original time")
    for k,offset in (("delay",60),("sale",900)):
        leg=r[k]
        need(leg["status"]=="seen" and leg["subsequent_dispute"] is False and num(leg["value"]) and leg["value"]>0,"valid leg")
        need(window(d,offset,leg["at"],leg["receipt"]),k+" window")
        need((F(leg["value"])/F(a["tick"])).denominator==1,"timing tick")
    b=r["sale"]
    delay=r["delay"]
    need(b["at"]==a["later_market_utc"] and b["value"]==a["later_bid"],"terminal bid")
    need(r["original_span"]==b["at"]-r["at"] and r["delayed_span"]==b["at"]-delay["at"],"spans")
    need(num(r["ask"]) and r["ask"]==a["ask"] and num(r["bid"]) and 0<r["bid"]<=r["ask"],"entry")
    need(num(r["minimum"]) and r["minimum"]==a["minimum"] and r["size"]=="above","size")
    vals=[]
    for s,x in (("original",r["ask"]),("delayed",delay["value"])):
        g=100*(b["value"]/x-1)
        n=D(".998")*g-D(".2")
        close(r[s]["gross"],g)
        close(r[s]["net"],n)
        need(r[s]["sign"]==("positive" if n>0 else "negative" if n<0 else "zero"),"net sign")
        vals.append(n)
    change=vals[1]-vals[0]
    close(r["difference"],change)
    need((r["difference"]==0)==(change==0),"difference tie")
    timing=packet["timing"]
    z=timing["all"]
    for field,v in (("first",vals[0]),("later",vals[1]),("difference",change),("all_original",vals[0])):
        metric(z[field],v)
    metric(timing["excluding"]["TAO"],None)
    need(same(timing["halves"][0],z),"first half")
    for field in ("first","later","difference","all_original"):
        metric(timing["halves"][1][field],None)
    need(z["matched"]==z["picks"]==1 and z["matrix"]["positive_to_positive"]==sum(z["matrix"].values())==1,"paired table")
    attribution=packet["attribution"]["attribution"]["0"]
    close(attribution["change"],change)
    close(attribution["mid"]+attribution["spread"],change)
    # Attribution later_bid is not the terminal BID. No unrecorded meaning is assumed.
    for kind,g in packet["outcomes"].items():
        for group,y in g.items():
            if kind=="flags" and group in ("overall","stable"):
                need(y["paired"]==y["count"]==y["above"]==2 and y["gross_positive"]==2 and y["net_positive"]==1,"flag counts")
                for k in ("gross","net"):
                    close(y[k],mean([x[k+"_pct"] for x in rows.values()]))
            else:
                need(y["paired"]==y["count"]==0 and y["gross"] is None and y["net"] is None,"empty outcome")
    return {"delay_event_s":delay["at"]-d,"sale_event_s":b["at"]-d,
            "paired_difference_pp":change,"flag_rows":len(rows),"matched":z["matched"]}


class Cases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        x=load()
        cls.p,cls.q,cls.f,cls.g,cls.t,cls.c=(x[k] for k in (
            "public-04.json","public-05.json","floors-04.json","floors-05.json","tick-01.json","flags-01.csv"))

    def test_released(self):
        print(release_delta(self.p,self.q,self.f,self.g))
        print(tick(self.t,self.c))

    def test_public_mutations(self):
        for change in (
            lambda q:q["records"][0].update(slot=False),
            lambda q:q["records"][0].update(ask=D("467.10000000000001")),
            lambda q:q.update(allocation="0.83"),
            lambda q:q["records"].append(q["records"][-1]),
            lambda q:q["records"].__setitem__(94,q["records"][97]),
            lambda q:q["records"][95].update(net=0),
            lambda q:q["records"][97].update(ask=D("4.503")),
            lambda q:q["records"][98].update(self_draw=True),
            lambda q:q["sources"].reverse(),
        ):
            q=deepcopy(self.q)
            change(q)
            with self.assertRaises(ValueError):
                release_delta(self.p,q,self.f,self.g)

    def test_floor_mutations(self):
        for change in (
            lambda g:g.update(code="0"*64),
            lambda g:g["by_slot"].reverse(),
            lambda g:g["all"].update(minimum_rows=115),
            lambda g:g["by_team"]["gaming"].update(pairs=27),
            lambda g:g["all"]["tiers"].append({"minimum":1,"observations":1}),
            lambda g:g["all"]["tiers"][0].update(minimum=True),
            lambda g:g["by_quote"]["USDT"].update(unknown=1),
        ):
            g=deepcopy(self.g)
            change(g)
            with self.assertRaises(ValueError):
                release_delta(self.p,self.q,self.f,g)

    def test_tick_mutations(self):
        for change in (
            lambda r:r.update(yes=True),
            lambda r:r.update(slot=False),
            lambda r:r.update(quote="USDC"),
            lambda r:r.update(decision=r["decision"]+1),
            lambda r:r.update(original_span=r["original_span"]+1),
            lambda r:r["delay"].update(at=r["at"]+60),
            lambda r:r["delay"].update(value=None),
            lambda r:r["delay"].update(subsequent_dispute=True),
            lambda r:r["delay"].update(value=D("182.20000001")),
            lambda r:r["sale"].update(receipt=r["decision"]+D("1020.0000001")),
            lambda r:r["sale"].update(value=D("182.1")),
            lambda r:r["sale"].update(value=0),
            lambda r:r.update(difference=None),
        ):
            t=deepcopy(self.t)
            change(t["timing_rows"][0])
            with self.assertRaises(ValueError):
                tick(t,self.c)

    def test_conditional_missingness(self):
        for change in (
            lambda t:t["timing"]["excluding"]["TAO"].update(mean=0),
            lambda t:t["timing"]["all"]["difference"].update(mean=None),
            lambda t:t["outcomes"]["nines"]["overall"].update(net=0),
            lambda t:t["timing_rows"].append(t["timing_rows"][0]),
            lambda t:t["timing"]["all"]["difference"].update(ties=True),
        ):
            t=deepcopy(self.t)
            change(t)
            with self.assertRaises(ValueError):
                tick(t,self.c)

    def test_csv_mutations(self):
        for before,after in (("tick,","price,"),("183.5,","183.50000001,"),
                             ("22:24:37.689Z","22:24:37.690Z"),("11,YES","10,YES"),
                             ("neither,11","both,11"),("YES,NO","YES,"),("4.499,","0,")):
            x=self.c.replace(before,after,1)
            self.assertNotEqual(x,self.c)
            with self.assertRaises(ValueError):
                tick(self.t,x)
        with self.assertRaises(ValueError):
            flags(self.c.strip()+"\n"+self.c.splitlines()[1])

    def test_windows(self):
        r=self.t["timing_rows"][0]
        d,e=r["decision"],r["at"]
        self.assertTrue(window(e,60,e+60,r["delay"]["receipt"]))
        self.assertFalse(window(d,60,e+60,r["delay"]["receipt"]))
        for shift in (60,900):
            u=d+shift
            for dt,dr,ok in (("0","0",True),("90","120",True),("90.001","100",False),
                             ("-0.001","0",False),("90","120.0000001",False),("90","89.999",False)):
                self.assertEqual(window(d,shift,u+D(dt),u+D(dr)),ok)

    def test_decode(self):
        for text in ('{"x":1,"x":2}',r'{"x":1,"\u0078":2}','{"x":NaN}','{"x":Infinity}'):
            with self.assertRaises(ValueError):
                decode(text)
        self.assertFalse(same({"slot":0},{"slot":False}))
        self.assertFalse(same([1],[D(1)]))


if __name__=="__main__":
    unittest.main(verbosity=2)
