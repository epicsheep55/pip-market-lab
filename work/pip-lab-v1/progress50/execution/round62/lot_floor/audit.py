"""PIP-434. One archived ZEC decision. No parameter search or portfolio replay."""
from pathlib import Path
from hashlib import sha256
from datetime import datetime,timedelta
from decimal import Decimal as D,ROUND_CEILING,localcontext
from math import gcd
import csv,io,json

LAB=Path(__file__).resolve().parents[4]
RUN=LAB/"progress50/ideas/round59"
PINS={"Plan.md":"7bc43ebe0ec380c7698dbd65c1b893549b036ebce1e3bb77609fa4819e6a8a89",
      "Sales.csv":"09368bb6daf5d03ebb0f779c7e8d3ee480077dc820f68fd3faca53bb04d3c19f",
      "Freeze.json":"94c1c3eed556b812f1ddedcb4844b971f152ab6e67535d2bc685c36729a73167",
      "Release.json":"09f63cce64821517ecc59f7d1270107cc8d2c279e23c6274203647d68d0feed3"}
DECISION="2025-10-08T18:00Z"
FEEDS=("kucoin","binance")


def pinned(file,digest):
    raw=file.read_bytes()
    assert sha256(raw).hexdigest()==digest
    return raw.decode("utf-8")


def stamp(i):
    return (datetime.fromisoformat(DECISION)+timedelta(hours=i)).strftime("%Y-%m-%dT%H:%MZ")


def read_hours(text):
    by_feed={f:{} for f in FEEDS}
    for r in csv.DictReader(io.StringIO(text),strict=True):
        if r["symbol"]!="ZEC" or not stamp(-1)<=r["hour"]<=stamp(73):
            continue
        values=by_feed[r["feed"]]
        i=len(values)-1
        assert r["hour"]==stamp(i)
        o,l,c=(D(r[k]) for k in ("open","low","close"))
        assert all(x.is_finite() for x in (o,l,c)) and 0<l<=min(o,c)
        values[i]=(o,l,c)
    assert all(len(v)==75 for v in by_feed.values())
    return by_feed


def check():
    raw={name:pinned(RUN/name,digest) for name,digest in PINS.items()}
    f,release=map(json.loads,(raw["Freeze.json"],raw["Release.json"]))
    assert release["files"]["Sales.csv"]==PINS["Sales.csv"] and f["plan"]==PINS["Plan.md"]
    assert f["normal_hold_hours"]==72 and f["extra_per_side"]==[0,200]
    name="teams/quantity_hold/Rules.json"
    limits={k:D(v) for k,v in json.loads(pinned(LAB/name,f["inputs"][name]))["ZEC"].items()}
    tick,step=limits["tick"],limits["step"]
    assert (tick,step)==(D(".001"),D(".0001"))
    src=pinned(RUN/"retest/primary.py",f["local"]["retest/primary.py"])
    assert 'terms=json.loads(RULES.read_bytes())' in src and "Prices(book,terms)" in src
    assert "evaluate(d,cap,self.rules[s],self.book.get((f,s),{}),m)" in src
    assert 'if price(hours,t,"low")<=buy*STOP:' in src
    assert 'q=((cap-x)//(buy*step*UP))*step' in src
    reviewer=pinned(RUN/"critic/check.py",f["local"]["critic/check.py"])
    assert "account(w,f,m,start,END,picks[f],books[f],rules,ref,cache)" in reviewer
    books=[]
    for key in ("recovery/Hours.csv","critic/Hours.csv"):
        assert f["local"][key]==release["files"][key]
        books.append(read_hours(pinned(RUN/key,f["local"][key])))
    assert books[0]==books[1]
    rows={}
    for row in csv.DictReader(io.StringIO(raw["Sales.csv"]),strict=True):
        if (row["window"],row["decision"],row["symbol"])!=("full",DECISION,"ZEC"):
            continue
        key=row["feed"],int(row["micro"])
        assert key not in rows
        rows[key]=row
    assert set(rows)=={(v,m) for v in FEEDS for m in (0,200)}
    cap,minimum,stop=map(D,(f["cap"],f["minimum"],f["stop"]))
    assert (cap,minimum,stop)==(D(".62"),D(".42"),D(".85"))
    up,down=D("1.001"),D(".999")
    def purchase(x):
        return (x*up/tick).to_integral_value(rounding=ROUND_CEILING)*tick
    def valid(q,price):
        assert q%step==0 and limits["minimum"]<=q<=limits["maximum"]
        assert max(limits["quote_min"],limits["min_funds"])<=q*price<=limits["quote_max"]
    facts={}
    with localcontext() as ctx:
        ctx.prec=50
        for venue,bars in books[0].items():
            prices=[value for triple in bars.values() for value in triple]
            scale=D(10)**max(-v.normalize().as_tuple().exponent for v in prices)
            grid=D(gcd(*(int(v*scale) for v in prices)))/scale
            assert grid==D(".001" if venue=="kucoin" else ".01")
            prior,buy=map(purchase,(bars[-1][2],bars[1][0]))
            trigger=buy*stop
            model_last=(trigger//tick)*tick
            data_last=(trigger//grid)*grid
            assert model_last<=trigger<model_last+tick and data_last<=trigger<data_last+grid
            # Expiry is the opening at index 73. No low in that bar can stop the position.
            end=next((i for i in range(1,73) if bars[i][1]<=trigger),73)
            assert end==(73 if venue=="kucoin" else 51)
            ref=bars[end][0] if end==73 else min(bars[end][0],trigger)
            sale=(ref*down//tick)*tick
            sizes={}
            for micro in (0,200):
                row=rows[venue,micro]
                assert (row["entry"],row["exit"],row["reason"])==(stamp(1),stamp(end),"time" if end==73 else "stop")
                fee=D(micro)/1000000
                for px in (prior,buy):
                    q=((cap-fee)//(px*step*up))*step
                    debit=q*px*up+fee
                    assert debit<=cap<debit+px*step*up and q*px>=minimum
                    valid(q,px)
                    valid(q,px*stop*down//tick*tick)
                valid(q,sale)
                credit=q*sale*down-fee
                expected=dict(cap=cap,units=q,buy=buy,sell=sale,debit=debit,credit=credit,
                              net=credit-debit,gross=q*(ref-bars[1][0]))
                assert all(D(row[k])==v for k,v in expected.items())
                sizes[str(micro)]={"units":str(q),"steps":int(q/step),"net":str(credit-debit)}
            facts[venue]=dict(observed_decimal_grid=str(grid),buy=str(buy),unrounded_stop=str(trigger),
                              highest_model_trigger=str(model_last),highest_observed_grid_trigger=str(data_last),
                              decisive_low=str(bars[51][1]),distance_model_ticks=str((bars[51][1]-trigger)/tick),
                              sell=str(sale),exit=stamp(end),sizes=sizes)
    return dict(rows=len(rows),decision=DECISION,model_tick=str(tick),unit_step=str(step),
                decisive_hour=stamp(51),hours_per_feed=75,feeds=facts,
                limits="Observed decimal spacing describes the archived open, low and close values only. Neither actual venue increments nor intrabar execution are established.")


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
