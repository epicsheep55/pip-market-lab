"""Rebuild the unranked December experiments from sealed, local inputs. Python 3.12."""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import itertools
import json
import math
import statistics
import sys
from collections import defaultdict
from decimal import Decimal as D, getcontext
from functools import lru_cache
from pathlib import Path

getcontext().prec = 38
ROOT = Path(__file__).resolve().parent
if sys.version_info[:2] != (3, 12) or not __debug__:
    raise RuntimeError("Use Python 3.12 with assertions enabled")
YEARS = tuple(range(2016, 2026))
START = D(40000)
ANNUAL = D(48000)
FRESH = START + ANNUAL
GOAL = START + 10 * ANNUAL
ALL = {
    2016: "NFLX AMZN ATVI NVDA TSS VRSN HRL FSLR",
    2017: "NVDA OKE FCX CSC AMAT",
    2018: "ALGN NRG FSLR VRTX MU",
    2019: "AMD ABMD TRIP AAP FTNT",
    2020: "AMD LRCX KLAC TGT CMG",
    2021: "TSLA ETSY CARR NVDA PYPL",
    2022: "DVN MRO FTNT SBNY F",
    2023: "OXY CEG HES MPC XOM SLB APA FSLR HAL MRO",
    2024: "NVDA META PANW RCL AMD",
    2025: "PLTR VST NVDA GEV AXON",
}
ALL = {y: tuple(s.split()) for y,s in ALL.items()}
EXTRAS = {y: tuple(sorted(ALL[y][3:])) for y in (2016,2023)}
DATES = {2016:"2015-12-23", 2023:"2022-12-29"}
ISSUES = {(2017,"CSC"),(2018,"FSLR"),(2022,"SBNY")} | {(2024,t) for t in ALL[2024]}
INDEX = {y:("SP",) for y in YEARS}
CASH = {y:() for y in YEARS}
PREV = "../published_leaders/"
PPC = "../company_price_source/PublicChecks.csv"
NEW = ["AP2015/Outcomes.csv", "CNN2022/Outcomes.csv"]
OLD3 = ["../december_three/first/Outcomes.csv","../december_three/second/Outcomes.csv"]
EXTRAFILES = [PPC, PREV+"Fresh.csv", "../december_three/Receipt.json"]
ZERO = D(0)
ONE = D(1)

def read_json(path):
    return json.loads((ROOT/path).read_text(encoding="utf-8-sig"))

def hashfile(path):
    return hashlib.sha256((ROOT/path).read_bytes()).hexdigest()

def check_lock(path):
    for f, v in read_json(path)["sha256"].items():
        assert hashfile(f) == v.lower(), (path,f,"receipt mismatch")

def rows(path):
    with (ROOT/path).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

def money(x):
    return None if x is None else f"{x:.2f}"

def flag(x, level=GOAL):
    return None if x is None else int(x >= level)

def when(y, date, opening):
    pub = dt.date.fromisoformat(date)
    assert (pub.year, pub.month) == (y-1, 12) and pub.day <= 29
    assert pub < dt.date.fromisoformat(opening), (y, date, opening)

def factor(r):
    """Tuple of lower, reported and upper wealth factors, or missing."""
    assert r["method"] in ("missing","annual","ratio","graph")
    if r["method"]=="missing":
        assert not any(r[k] for k in ("start","end","percent","precision"))
        return None
    assert r["source"].startswith("https://")
    half = D(r["precision"])/2
    assert half>0
    if r["method"]=="annual":
        assert r["start"] == r["end"] == ""
        f = tuple(ONE+(D(r["percent"])+i*half)/100 for i in (-1,0,1))
    else:
        assert not r["percent"] and D(r["start"]) > half
        f = tuple((D(r["end"])+i*half)/(D(r["start"])-i*half) for i in (-1,0,1))
    assert 0 < f[0] < f[1] < f[2]
    return f

def data():
    check_lock("Freeze.json")
    check_lock("ScoreLock.json")
    values, dates, provenance = {}, {}, {}
    for r in rows(PREV+"Index.csv"):
        y = int(r["year"])
        assert y in YEARS and y not in dates
        dates[y] = r["start"],r["end"]
        assert dates[y][0].startswith(f"{y-1}-12-") and dates[y][1].startswith(f"{y}-12-")
        values[y,"SP"]=factor(dict(r,method="annual",start="",end=""))
    assert tuple(dates)==YEARS and all(dates[y][1]==dates[y+1][0] for y in YEARS[:-1])
    previous = []
    for region in ("early","middle","recent"):
        base = PREV+region+"/"
        assert hashfile(base+"Selections.csv")==read_json(base+"SelectionLock.json")["sha256"].lower()
        for s,r in zip(rows(base+"Selections.csv"),rows(base+"Outcomes.csv"),strict=True):
            y,rank,t = int(s["signal_year"])+1,int(s["rank"]),s["ticker"]
            assert (y,rank,t)==(int(r["signal_year"])+1,int(r["rank"]),r["ticker"])
            previous.append((y,rank))
            if y in EXTRAS:
                assert not t and factor(r) is None
                continue
            assert ALL[y][rank-1]==t
            when(y,s["published"],dates[y][0])
            if s["as_of"]: assert s["as_of"] <= s["published"]
            values[y,t] = factor(r)
            provenance[y,t] = (s["published"],rank,base+"Outcomes.csv",r["source"])
    assert previous==list(itertools.product(YEARS,range(1,6)))
    for y,base,extra in zip(EXTRAS, OLD3, NEW, strict=True):
        when(y,DATES[y],dates[y][0])
        for file,first in [(base,True),(extra,False)]:
            section=rows(file)
            assert tuple(r["ticker"] for r in section)==(ALL[y][:3] if first else ALL[y][3:])
            for i,r in enumerate(section,1):
                assert int(r["signal_year"])==y-1 and r["rank"]==(str(i) if first else "")
                key = (y,r["ticker"])
                values[key]=factor(r)
                provenance[key]=(DATES[y],r["rank"],file,r["source"])
    assert len(values)==68 and len(provenance)==58
    checked={}
    for r in rows(PPC):
        y,t=int(r["year"]),r["ticker"]
        if t not in EXTRAS.get(y,()) or values[y,t] is None: continue
        assert (r["start"],r["end"])==dates[y]
        low,mid,high=values[y,t]
        archive=D(r["archive_pct"])
        assert (low-1)*100-D(".25") <= archive <= (high-1)*100+D(".25"), (y,t)
        checked[y,t]=archive
    return values, dates, provenance, checked

def order(budget, f, rate):
    """Net proceeds, two fees, exposure. f=None requires an unknown sale."""
    bought=(budget-1)/(1+rate)
    if bought < 25: return budget,ZERO,ZERO
    if f is None: return None,None,bought
    gross = bought*f
    fees = 2+rate*(bought+gross)
    result = gross*(1-rate)-1
    assert abs((result-budget) - (gross-bought-fees))<D("1E-25")
    return result,fees,bought

def stats(xs):
    seq = [x for x in xs if x is not None]
    return dict(cases=len(xs),complete=len(seq),hits=sum(x>=GOAL for x in seq),missing=len(xs)-len(seq),
                minimum=money(min(seq,default=None)),median=money(statistics.median(seq) if seq else None),
                maximum=money(max(seq,default=None)))

def variants():
    yield ("all", EXTRAS[2016],EXTRAS[2023],ALL)
    for ap,cnn in itertools.product(*(itertools.combinations(x,2) for x in EXTRAS.values())):
        yield ("pair",ap,cnn,dict(ALL) | {2016:ALL[2016][:3]+ap,2023:ALL[2023][:3]+cnn})

def wealth(values,rate):
    @lru_cache(maxsize=None)
    def parameters(y,hold,skipped,precision):
        active = [t for t in hold if t not in skipped]
        gross = [values[y,t] for t in active]
        if None in gross: return None
        v = sum((f[precision] for f in gross),ZERO)*(1-rate)/(1+rate)
        return v,len(active)
    def calc(holdings,precision=1,skip=None,initial=START):
        """Exact aggregation of equal-dollar tickets. Idle slots earn no interest."""
        cash=initial
        vals=[]
        for y,hold in holdings.items():
            if cash is not None and hold and (cash/len(hold)-1)/(1+rate) >= 25:
                excluded = () if skip is None else skip.get(y,())
                amounts = parameters(y,hold,excluded,precision)
                if amounts is None:
                    cash = None
                else:
                    gross, active = amounts
                    b=cash/len(hold)
                    cash = (b-1)*gross - active + b*(len(hold)-active)
            vals.append(cash)
        return vals
    return calc

def skip_best(holdings,values):
    if any(values[y,t] is None for y,hold in holdings.items() for t in hold): return None
    return {y:(min(hold,key=lambda t:(-values[y,t][1],t)),) for y,hold in holdings.items() if hold}

def fresh_details(hold,y,values,rate,unavailable=()):
    count = 0
    known = START if not hold else ZERO
    missing=[]
    for t in hold:
        f = values[y,t]
        result,_,n = order(START/len(hold),None if (y,t) in unavailable or f is None else f[1],rate)
        if result is None: missing.append(t)
        else:
            count+=int(n>0)
            known+=result
    return dict(priced=count,missing=" ".join(missing),known=known,
                needed=max(ZERO,FRESH-known) if missing else None,
                fresh=None if missing else known)

def write_table(records):
    f=io.StringIO(newline="")
    w=csv.DictWriter(f,fieldnames=list(records[0]),lineterminator="\n")
    w.writeheader()
    w.writerows(records)
    return f.getvalue()

def json_text(obj):
    return json.dumps(obj,indent=2,ensure_ascii=False)+"\n"

def hit_pairs(vals, level):
    return sum(a is not None and b is not None and min(a,b)>=level
               for a,b in itertools.pairwise(vals))

def gain(x,y):
    return None if x is None or y is None else x-y

def rate_pct(x,y):
    return None if x is None or y is None else f"{(x/y-1)*100:.5f}"

def overview(path,fr):
    end=path[-1]
    gains=[gain(x,y) for x,y in zip(path,[START]+path[:-1])]
    return dict(year1=money(path[0]), year10=money(end), hit=flag(end),
        net=money(gain(end,START)),
        avg_per_year=money((end-START)/10) if end is not None else None,
        avg_per_month=money((end-START)/120) if end is not None else None,
        cagr_pct=f"{100*((end/START)**D('0.1')-1):.5f}" if end is not None else None,
        gain2025=money(gains[-1]),return2025_pct=rate_pct(end,path[-2]),
        annual_hits=[y for y,g in zip(YEARS,gains) if g is not None and g>=ANNUAL],
        loss_years=[y for y,g in zip(YEARS,gains) if g is not None and g<0],
        cumulative_hits=[y for y,p in zip(YEARS,path) if p is not None and p>=START+ANNUAL*(y-2015)],
        fresh_hits=[y for y,f in zip(YEARS,fr) if f is not None and f>=FRESH],
        repeated_fresh_pairs=hit_pairs(fr,FRESH),repeated_gain_pairs=hit_pairs(gains,ANNUAL),
        years_priced=sum(f is not None for f in fr))

def run():
    values, dates, provenance, checked = data()
    tables = defaultdict(list)
    summary = {
        "period":[dates[2016][0],dates[2025][1]], "nominal_USD_target":int(GOAL),
        "slots":len(provenance),"unique_tickers":len({t for y,t in provenance}),
        "missing":[[y,t] for (y,t),v in values.items() if v is None],
        "strict_exclusions":sorted(ISSUES),"real_trades":0,
        "unidentified_AP_names":2, "original_five_unresolved":[2016,2023],
        "monthly_or_withdrawal_observations":0,"costs_bps":{}
    }
    for (y,t),(pub,rank,file,source) in provenance.items():
        f=values[y,t]
        lo,mid,hi=(None,)*3 if f is None else tuple(f"{(x-1)*100:.9f}" for x in f)
        tables["Register"].append(dict(year=y,ticker=t,rank=rank,published=pub,start=dates[y][0],
            end=dates[y][1],return_pct=mid,low_pct=lo,high_pct=hi,archived_pct=checked.get((y,t)),
            evidence=file,source=source))
    original={(int(r["year"]),r["cost"]):r for r in rows(PREV+"Fresh.csv")}
    for bps in (5,20):
        rate=D(bps)/10000
        calc=wealth(values,rate)
        details=summary["costs_bps"][str(bps)]={}
        buy_hold=math.prod(values[y,"SP"][1] for y in YEARS)
        details["continuous_index_end"]=money(order(START,buy_hold,rate)[0])
        details["cash_end"]=money(START)
        for case,holdings in (("all",ALL),("reset_index",INDEX),("cash",CASH)):
            path=calc(holdings)
            fresh=[]
            assert calc(holdings,initial=D(8)) == [D(8)]*10
            for i,(y,hold) in enumerate(holdings.items()):
                opening=START if i==0 else path[i-1]
                end=path[i]
                gain_y=gain(end,opening)
                fr=fresh_details(hold,y,values,rate)
                fresh.append(fr["fresh"])
                if case=="all" and y not in EXTRAS:
                    assert money(fr["fresh"])==money(D(original[y,("standard" if bps==5 else "higher")]["basket"]))
                fees=ZERO
                check=opening if not hold else ZERO
                for t in hold:
                    f=values[y,t]
                    budget=None if opening is None else opening/len(hold)
                    net,fee,bought=(None,)*3 if budget is None else order(budget,None if f is None else f[1],rate)
                    if net is not None:
                        check+=net
                        fees+=fee
                    tables["Positions"].append(dict(bps=bps,case=case,year=y,ticker=t,
                        budget=money(budget),notional=money(bought),fees=money(fee),net=money(net),
                        gain=money(gain(net,budget))))
                if end is not None: assert abs(end-check)<D("1E-25")
                milestone=START+(i+1)*ANNUAL
                tables["Annual"].append(dict(bps=bps,case=case,year=y,opening=money(opening),
                    closing=money(end),gain=money(gain_y),fresh=money(fr["fresh"]),fees=money(fees) if end is not None else None,
                    return_pct=rate_pct(end,opening),milestone=int(milestone),cumulative_hit=flag(end,milestone),
                    annual_hit=flag(gain_y,ANNUAL),fresh_hit=flag(fr["fresh"],FRESH),priced=fr["priced"],
                    missing=fr["missing"],known_fresh=money(fr["known"]),needed=money(fr["needed"])))
            details[case]=overview(path,fresh)

        strict=wealth(values | {k:None for k in ISSUES},rate)
        assert strict(ALL)[1:]==[None]*9
        details["strict_decade_end"]=None
        details["strict_priced_years"]=[]
        for y,hold in ALL.items():
            fr=fresh_details(hold,y,values,rate,ISSUES)
            if fr["fresh"] is not None: details["strict_priced_years"].append(y)
            tables["Withheld"].append(dict(bps=bps,year=y,priced=fr["priced"],unpriced=fr["missing"],
                known_proceeds=money(fr["known"]),needed_to_reach_88000=money(fr["needed"]),
                fresh=money(fr["fresh"]),continuing=money(strict(ALL)[y-2016])))
        all_pairs=[]
        removals=defaultdict(list)
        singles={}
        for case,ap,cnn,holdings in variants():
            assert strict(holdings)[-1] is None
            assert calc(holdings,initial=D(8))==[D(8)]*10
            ident = dict(bps=bps,case=case,ap=" ".join(ap),cnn=" ".join(cnn))
            path = calc(holdings)
            end=path[-1]
            low,high=(calc(holdings,precision=j)[-1] for j in (0,2))
            if end is not None: assert low<=end<=high
            excluded=skip_best(holdings,values)
            reduced=None if excluded is None else calc(holdings,skip=excluded)[-1]
            fresh=[calc({y:hold})[0] for y,hold in holdings.items()]
            obs=overview(path,fresh)
            if case=="pair":
                all_pairs.append((ap,cnn,end,low,high,reduced,obs))
            else:
                details["all"].update(low=money(low),high=money(high),drop_best=money(reduced),best=excluded)
            tables["Scenarios"].append(dict(**ident,year1=money(path[0]),year9=money(path[-2]),
                year10=money(end),year10_low=money(low),year10_high=money(high),
                gain2025=obs["gain2025"],hit=flag(end),drop_best=money(reduced),low_hit=flag(low),high_hit=flag(high),
                annual_mean=obs["avg_per_year"],monthly_mean=obs["avg_per_month"],cagr_pct=obs["cagr_pct"],
                gain2025_pct=obs["return2025_pct"],fresh_hits=len(obs["fresh_hits"]),
                repeated_fresh=obs["repeated_fresh_pairs"],annual_hits=len(obs["annual_hits"]),
                loss_years=len(obs["loss_years"]),years_priced=obs["years_priced"],
                fresh2023=money(fresh[7]),missing=" ".join(f"{y}/{t}" for y,h in holdings.items() for t in h if values[y,t] is None)))

            names=sorted({t for h in holdings.values() for t in h})
            tests=[("issuer",t,[y for y,h in holdings.items() if t in h]) for t in names]
            tests.extend((str(y),t,[y]) for y in EXTRAS for t in holdings[y][3:])
            for scope,t,years in tests:
                skip={y:(t,) for y in years}
                alt=calc(holdings,skip=skip)[-1]
                lost=None if end is None or alt is None else int(alt<GOAL<=end)
                gained=None if end is None or alt is None else int(end<GOAL<=alt)
                tables["Removals"].append(dict(**ident,scope=scope,ticker=t,removed_end=money(alt),
                    lost_hit=lost,years=" ".join(map(str,years)),gained_hit=gained,original=money(end),
                    reduction=money(gain(end,alt)),removed_hit=flag(alt)))
                if case=="pair": removals[scope,t].append((end,alt,lost,gained))
                else: singles[scope,t]=(alt,lost,gained)
        assert len(all_pairs)==210 and len({(a,c) for a,c,*_ in all_pairs})==210
        for pos,label in [(2,"pairs"),(3,"pairs_low"),(4,"pairs_high"),(5,"pairs_drop_best")]:
            details[label]=stats([item[pos] for item in all_pairs])
        details["pair_paths_with_fresh_hit"]=sum(bool(item[6]["fresh_hits"]) for item in all_pairs)
        details["pair_paths_with_repeated_fresh_hits"]=sum(bool(item[6]["repeated_fresh_pairs"]) for item in all_pairs)
        for (scope,t),items in sorted(removals.items()):
            inc=stats([e for e,a,l,g in items])
            exc=stats([e for ap,cnn,e,*_ in all_pairs
                if (t not in ap if scope=="2016" else t not in cnn if scope=="2023" else
                    t not in ap+cnn and not any(t in (ALL[y][:3] if y in EXTRAS else ALL[y]) for y in YEARS))])
            assert inc["cases"]+exc["cases"]==210
            assert inc["hits"]+exc["hits"]==details["pairs"]["hits"]
            alt,lt,gt=singles[scope,t]
            tables["Exposure"].append(dict(bps=bps,scope=scope,ticker=t,with_cases=inc["cases"],
                with_complete=inc["complete"],with_hits=inc["hits"],without_cases=exc["cases"],
                without_complete=exc["complete"],without_hits=exc["hits"],pairs_losing_hit=sum(l==1 for e,a,l,g in items),
                pairs_gaining_hit=sum(g==1 for e,a,l,g in items),
                pairs_still_above=sum(e is not None and a is not None and min(e,a)>=GOAL for e,a,l,g in items),
                all_removed_end=money(alt),all_lost=lt,all_gained=gt))

    tables["Register"].sort(key=lambda row:(row["year"],ALL[row["year"]].index(row["ticker"])))
    summary["row_counts"]={k:len(v) for k,v in tables.items()}
    assert len(tables["Scenarios"])==422 and len(tables["Annual"])==60
    assert len(tables["Positions"])==136 and len(tables["Withheld"])==20
    assert len(tables["Exposure"])==2*(summary["unique_tickers"]+12)
    return {k+".csv":write_table(v) for k,v in tables.items()} | {"Summary.json":json_text(summary)}

def guards():
    for wrong in ("2022-12-30","2023-01-01","2022-11-30","2022-12-29"):
        try: when(2023,wrong,"2022-12-29")
        except AssertionError: pass
        else: raise AssertionError(wrong)
    assert len(list(variants()))==211
    assert sum(map(len,ALL.values()))==58
    assert all(sum(map(len,h.values()))==50 for _,_,_,h in list(variants())[1:])
    f=factor(dict(method="graph",start="100",end="101",precision="1",percent="",source="https://example.org"))
    assert f==(ONE,D("1.01"),D("101.5")/D("99.5"))
    for rate in (D(".0005"),D(".002")):
        assert order(D(8),None,rate)==(D(8),ZERO,ZERO)
        assert order(25*(1+rate)+1,ONE,rate)[2]==25
        assert order(25*(1+rate)+D(".99"),ONE,rate)[2]==0
        assert order(D(40000),None,rate)[0] is None
        flat={ (y,t):(ONE,ONE,ONE) for y,h in ALL.items() for t in h }
        calc=wealth(flat,rate)
        assert calc(ALL,initial=D(8))==[D(8)]*10
        assert calc(CASH)==[START]*10
        assert skip_best(ALL,flat)[2016]==("AMZN",)
        a=calc({2016:ALL[2016]},skip={2016:("NVDA",)})[-1]
        assert abs(a-(START/8+7*order(START/8,ONE,rate)[0]))<D("1e-27")
        assert a>calc(ALL)[0]
        flat=flat | {(2023,"XOM"):None}
        assert wealth(flat,rate)(ALL)[7:]==[None]*3
        assert wealth(flat,rate)(ALL,skip={2023:("XOM",)})[-1] is not None
        assert fresh_details(ALL[2023],2023,flat,rate)["priced"]==9
        assert fresh_details(ALL[2023],2023,flat,rate)["fresh"] is None
        assert skip_best(ALL,flat) is None
        assert sum(wealth(flat,rate)(h)[-1] is None for *_,h in list(variants())[1:])==60
    print("Synthetic timing, missingness, cash, ticket costs, widths, ties and pair tests passed.")

def receipt(files):
    return json_text(dict(utc=dt.datetime.now(dt.UTC).isoformat(),
                          sha256={f:hashfile(f) for f in files}))

def store_once(name,text):
    with (ROOT/name).open("x",encoding="utf-8",newline="") as f: f.write(text)

if __name__ == "__main__":
    action=sys.argv[1] if len(sys.argv)==2 else "check"
    guards()
    check_lock("Freeze.json")
    if action=="lock":
        store_once("ScoreLock.json",receipt(["study.py","Freeze.json"]+EXTRAFILES))
        print("Locked code. No portfolios scored.")
    elif action in ("check","build"):
        check_lock("ScoreLock.json")
        if action=="build": store_once("SourceLock.json",receipt(["ScoreLock.json"]+NEW))
        check_lock("SourceLock.json")
        output=run()
        if action=="build":
            for k,v in output.items(): store_once(k,v)
            store_once("Receipt.json",receipt(["SourceLock.json"]+list(output)))
        check_lock("Receipt.json")
        for k,v in output.items(): assert v.encode("utf-8")== (ROOT/k).read_bytes(), k
        print("Rebuilt",len(output),"files in memory. All recorded hashes and exact output bytes match.")
    elif action!="test":
        raise SystemExit("Use test, lock, build or check.")
