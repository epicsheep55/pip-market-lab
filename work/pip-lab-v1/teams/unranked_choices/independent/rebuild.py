"""Independent, exact-rational replay. No lead code or derived tables are used."""
from __future__ import annotations

import csv
import datetime as dt
from fractions import Fraction as Q
from functools import cache
from hashlib import sha256
from itertools import combinations, product
import json
import math
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PRIOR = ROOT.parent / "published_leaders"
THREE = ROOT.parent / "december_three"
YEARS = tuple(range(2016, 2026))
# Transcribed from the article identities and the original eight regional selections.
AP = "NVDA TSS VRSN HRL FSLR".split()
CNN = "MPC XOM SLB APA FSLR HAL MRO".split()
GROUPS = {2016: AP, 2023: CNN}
LEADERS = {
    y: tuple(t.split()) for y,t in zip(YEARS, (
        "NFLX AMZN ATVI", "NVDA OKE FCX CSC AMAT", "ALGN NRG FSLR VRTX MU",
        "AMD ABMD TRIP AAP FTNT", "AMD LRCX KLAC TGT CMG", "TSLA ETSY CARR NVDA PYPL",
        "DVN MRO FTNT SBNY F", "OXY CEG HES", "NVDA META PANW RCL AMD",
        "PLTR VST NVDA GEV AXON"), strict=True)}
OFFER_DATE = {2016: "2015-12-23", 2023: "2022-12-29"}
ENTRY = Q(40000)
BENCH = Q(520000)
BPS = (5,20)
FROZEN_PLAN = "98f0dbd1ad0742937f5e251f7168e16aecd73a498f50072fbbba11486a576eaa"


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def rows(p):
    with p.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def check_day(day, year, last):
    at = dt.date.fromisoformat(day)
    return dt.date(year-1,12,1) <= at <= dt.date(year-1,12,29) and at < last


def last_close(year):
    # For this date range, the year's final weekday is an open session.
    day = dt.date(year,12,31)
    return day - dt.timedelta(days=max(0,day.weekday()-4))


def factor(row, direction=0):
    kind=row["method"]
    assert direction in (-1,0,1)
    if kind == "missing":
        assert not (row["start"] or row["end"] or row["percent"])
        return None
    assert row["source"].startswith("https://") and Q(row["precision"])>0
    delta=direction*Q(row["precision"])/2
    if kind=="annual":
        assert not (row["start"] or row["end"])
        f=1+(Q(row["percent"])+delta)/100
    else:
        assert kind in ("graph","ratio") and not row["percent"]
        f=(Q(row["end"])+delta)/(Q(row["start"])-delta)
    assert f>0
    return f


def raw(prior_only=False):
    assert sys.version_info[:2]==(3,12) and __debug__, "Use Python 3.12 without -O"
    freeze=read(ROOT/"Freeze.json")
    assert digest(ROOT/"Plan.md")==FROZEN_PLAN
    for p,h in freeze["sha256"].items():
        assert digest(ROOT/p)==h, p
    base=read(THREE/"Freeze.json")
    for p,h in base["sha256"].items():
        assert digest(THREE/p)==h, p
    assert dt.datetime.fromisoformat(base["utc"]) < dt.datetime.fromisoformat(freeze["utc"])
    index=rows(PRIOR/"Index.csv")
    rates={}
    records={}
    missing=set()
    for y,row in zip(YEARS,index,strict=True):
        assert int(row["year"])==y
        assert row["start"]==last_close(y-1).isoformat() and row["end"]==last_close(y).isoformat()
        rates[y]=1+Q(row["percent"])/100
    for region in ["early","middle","recent"]:
        d=PRIOR/region
        seal=read(d/"SelectionLock.json")
        assert seal["sha256"]==digest(d/"Selections.csv")
        assert dt.datetime.fromisoformat(seal["utc"])<dt.datetime.fromisoformat(freeze["utc"])
        a=rows(d/"Selections.csv")
        b=rows(d/"Outcomes.csv")
        for s,r in zip(a,b,strict=True):
            assert all(s[k]==r[k] for k in ["signal_year","ticker","rank"])
            y=int(s["signal_year"])+1
            rank=int(s["rank"])
            assert 1<=rank<=5
            if y in GROUPS:
                assert not s["ticker"] and r["method"]=="missing"
                missing.add((y,rank))
                continue
            assert s["ticker"]==LEADERS[y][rank-1]
            assert check_day(s["published"],y,last_close(y-1))
            if s["as_of"]:
                assert dt.date(y-1,12,1)<=dt.date.fromisoformat(s["as_of"])<=dt.date.fromisoformat(s["published"])
            key=y,s["ticker"]
            assert key not in records
            records[key]=r
    assert len(records)==40
    assert missing==set(product(GROUPS,range(1,6)))
    for y,dir1,dir2 in ((2016,"first","AP2015"),(2023,"second","CNN2022")):
        assert check_day(OFFER_DATE[y],y,last_close(y-1))
        top=rows(THREE/dir1/"Outcomes.csv")
        assert [r["rank"] for r in top]==["1","2","3"]
        assert [r["ticker"] for r in top]==list(LEADERS[y])
        extra=[] if prior_only else rows(ROOT/dir2/"Outcomes.csv")
        if not prior_only:
            assert [r["ticker"] for r in extra]==GROUPS[y]
            assert all(r["rank"]=="" for r in extra)
        for r in top+extra:
            assert int(r["signal_year"])==y-1 and (y,r["ticker"]) not in records
            records[y,r["ticker"]]=r
    assert len(records)==(46 if prior_only else 58)
    by_band={q:{k:factor(r,q) for k,r in records.items()} for q in (-1,0,1)}
    for k,v in by_band[0].items():
        if v is not None:
            assert by_band[-1][k]<v<by_band[1][k]
    return rates,by_band


@cache
def coefficients(n,idle,total_growth,bps):
    """Exact affine equivalent of n equal slices rebalanced at the same close.
    Total proceeds = (cash slices/n + fee-adjusted growth/n) * opening wealth
    minus adjusted growth on fixed buy fees and the fixed sales fees.
    """
    growth = Q(10000-bps, 10000+bps)*total_growth
    return (growth+idle)/n, growth+(n-idle)


def close(capital,tickers,year,prices,bps,absent=frozenset()):
    if capital is None:
        return None
    n=len(tickers)
    if capital < n*(1+Q(25*(10000+bps),10000)):
        return capital
    active=[prices[year,t] for t in tickers if (year,t) not in absent]
    if None in active:
        return None
    a,c=coefficients(n,n-len(active),sum(active,Q()),bps)
    return a*capital-c


def replay(universe,prices,bps,omit=frozenset(),start=ENTRY):
    values=[start]
    for y in YEARS:
        values.append(close(values[-1],universe[y],y,prices,bps,omit))
    return values


def best(universe,prices):
    pairs=set()
    for y,names in universe.items():
        if any(prices[y,t] is None for t in names):
            return None
        pairs.add((y,min(names,key=lambda t:(-prices[y,t],t))))
    return pairs


def dollars(q):
    if q is None:
        return ""
    pennies=round(q*100)
    return ("-" if pennies<0 else "") + f"{abs(pennies)//100}.{abs(pennies)%100:02d}"


def above(x):
    return "" if x is None else str(int(x>=BENCH))


def grids():
    yield "all",sorted(AP),sorted(CNN)
    for ap,cnn in product(combinations(sorted(AP),2),combinations(sorted(CNN),2)):
        yield "pair",ap,cnn


def safety():
    assert len(list(grids()))==211
    assert len({tuple(map(tuple,(a,b))) for t,a,b in grids() if t=="pair"})==210
    assert not check_day("2022-12-30",2023,last_close(2022))
    assert not check_day("2017-12-29",2018,last_close(2017))
    assert check_day("2022-12-29",2023,last_close(2022))
    u={y:("A","B","C") for y in YEARS}
    p={(y,t):Q(2 if t=="C" else 1) for y in YEARS for t in u[y]}
    assert best(u,p)=={(y,"C") for y in YEARS}
    p[2018,"A"]=Q(2)
    assert (2018,"A") in best(u,p)
    for bps in BPS:
        r=Q(bps,10000)
        opening=25*(1+r)+1
        assert close(opening,["A"],2016,p,bps)==25*(1-r)-1
        assert close(opening-Q("0.01"),["A"],2016,p,bps)==opening-Q("0.01")
        for n in (5,8,10):
            names=tuple(str(i) for i in range(n))
            values={(2016,t):Q(int(t)+5,3) for t in names}
            removed={(2016,"1")}
            # Sanity check the affine rule against an explicit per-ticket ledger.
            individual=ENTRY/n
            invested=(individual-1)/(1+r)
            manual=sum((individual if (2016,t) in removed else invested*values[2016,t]*(1-r)-1) for t in names)
            assert close(ENTRY,names,2016,values,bps,removed)==manual
        assert replay(u,p,bps,start=Q(8))==[8]*11
        broken={**p,(2018,"A"):None}
        assert replay(u,broken,bps)[3:]==[None]*8
        assert replay(u,broken,bps,{(2018,"A")})[-1] is not None
        assert best(u,broken) is None


def rebuilt():
    safety()
    rates,by_band=raw()
    central=by_band[0]
    results={}
    tests={}
    annual={}
    hold={}
    withheld={}
    for bps in BPS:
        # Single unbroken purchase, with fees only at the two endpoints.
        lump=math.prod(rates.values())
        hold[bps]=dollars(close(ENTRY,["index"],2016,{(2016,"index"):lump},bps))
        for case,ap,cnn in grids():
            key=(str(bps),case," ".join(ap)," ".join(cnn))
            selections={2016:tuple(ap),2023:tuple(cnn)}
            universe={y:LEADERS[y]+selections.get(y,()) for y in YEARS}
            exposures={(y,t) for y in YEARS for t in universe[y]}
            assert len(exposures)==(58 if case=="all" else 50)
            paths={q:replay(universe,by_band[q],bps) for q in (-1,0,1)}
            v=paths[0]
            assert replay(universe,central,bps,start=Q(8))[-1]==8
            winner=best(universe,central)
            minus= None if winner is None else replay(universe,central,bps,winner)[-1]
            results[key]=dict(year1=dollars(v[1]),year9=dollars(v[9]),year10=dollars(v[10]),
                year10_low=dollars(paths[-1][-1]),year10_high=dollars(paths[1][-1]),
                gain2025=dollars(None if v[-1] is None else v[-1]-v[-2]),
                hit=above(v[-1]),drop_best=dollars(minus))
            assert (v[-1] is None) == any(central[p] is None for p in exposures)
            if v[-1] is not None:
                assert paths[-1][-1]<=v[-1]<=paths[1][-1]
            for scope,names in [("issuer",sorted({t for y,t in exposures})),("2016",ap),("2023",cnn)]:
                for t in names:
                    omit={(y,t) for y in YEARS if scope=="issuer" or scope==str(y)}
                    end=replay(universe,central,bps,omit)[-1]
                    lost="" if v[-1] is None or end is None else str(int(v[-1]>=BENCH>end))
                    tests[key+(scope,t)]={"removed_end":dollars(end),"lost_hit":lost}
            if case=="all":
                contested={(2017,"CSC"),(2018,"FSLR"),(2022,"SBNY")}|{(2024,t) for t in universe[2024]}
                restricted={**central,**{p:None for p in contested}}
                assert replay(universe,restricted,bps)[-1] is None
                withheld[bps]={}
                for y in YEARS:
                    if y in {2017,2018,2022,2024}:
                        assert close(ENTRY,universe[y],y,restricted,bps) is None
                        count=sum((y,t) in contested for t in universe[y])
                        known=close(ENTRY,universe[y],y,central,bps,contested)-count*ENTRY/len(universe[y])
                        withheld[bps][y]={"missing":count,"known":dollars(known),"needed":dollars(88000-known)}
                for name,groups,values,ignore in [
                    ("all",universe,central,set()),("cash",universe,central,exposures),
                    ("reset_index",{y:("index",) for y in YEARS},{(y,"index"):rates[y] for y in YEARS},set())]:
                    seq=replay(groups,values,bps,ignore)
                    for j,y in enumerate(YEARS):
                        beg,end=seq[j:j+2]
                        annual[str(bps),name,str(y)]=dict(opening=dollars(beg),closing=dollars(end),
                            gain=dollars(None if end is None else end-beg),
                            fresh=dollars(close(ENTRY,groups[y],y,values,bps,ignore)))
    return results,tests,annual,hold,withheld


if __name__=="__main__":
    safety()
    raw(prior_only=True)
    print("Prior hashes, dates, identities, 46 source rows and synthetic accounting checks passed. No outcomes scored.")
