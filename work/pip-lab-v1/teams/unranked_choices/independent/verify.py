"""Compare independent predictions with the displayed tables. Always offline."""
from __future__ import annotations

import collections
import datetime as dt
from decimal import Decimal as D
import json
from pathlib import Path
import runpy
import sys
from statistics import median

h=Path(__file__).resolve().parent
root=h.parent
core=runpy.run_path(str(h/"rebuild.py"))
rows=core["rows"]
read=core["read"]
digest=core["digest"]
assert __debug__ and sys.version_info[:2]==(3,12)
seal=read(h/"LogicLock.json")
for f,sha in seal["sha256"].items():
    assert digest(h/f)==sha, f


def usd(x):
    return f"{x:.2f}"


def compare(prediction,filename,key,fields=None):
    seen=set()
    n=0
    for row in rows(root/filename):
        name=tuple(row[k] for k in key)
        assert name not in seen, (filename,"duplicate key",name)
        seen.add(name)
        assert name in prediction,(filename,"unexpected key",name)
        expected=prediction[name]
        for field in fields or expected:
            assert row[field]==expected[field], (filename,name,field,row[field],expected[field])
            n+=1
    assert seen==prediction.keys(), (filename,"missing",list(prediction.keys()-seen)[:5])
    return {"rows":len(seen),"fields":n}


def findings(bps,scenario,removals,annual,hold,withheld):
    pair={k:r for k,r in scenario.items() if k[0]==bps and k[1]=="pair"}
    full,=[k for k in scenario if k[:2]==(bps,"all")]
    valid={k:r for k,r in pair.items() if r["year10"]}
    wealth=sorted(D(r["year10"]) for r in valid.values())
    good={k for k,r in valid.items() if r["hit"]=="1"}
    optional={}
    for y,column,expected in [(2016,2,84),(2023,3,60)]:
        for symbol in core["GROUPS"][y]:
            did={k for k in pair if symbol in k[column].split()}
            assert len(did)==expected
            lost=sum(removals[(*k,str(y),symbol)]["lost_hit"]=="1" for k in did)
            optional[str(y)+"."+symbol]=dict(exposed=len(did),priced=len(did & valid.keys()),
                hits=len(did & good),hits_without_exposure=len(good-did),lost_if_cash_that_year=lost,
                primary_if_cash_that_year=removals[(*full,str(y),symbol)]["removed_end"])
    by_issuer=collections.defaultdict(list)
    primary_omit={}
    for k,v in removals.items():
        if k[0]!=bps or k[4]!="issuer":
            continue
        if k[1]=="pair":
            by_issuer[k[5]].append((k[:4],v))
        else:
            primary_omit[k[5]]=v["removed_end"]
    count_lost={s:sum(v["lost_hit"]=="1" for k,v in values) for s,values in by_issuer.items()}
    for s in by_issuer:
        assert count_lost[s]<=len(good)
    nvda=[D(v["removed_end"]) for _,v in by_issuer["NVDA"] if v["removed_end"]]
    assert len(by_issuer["NVDA"])==210  # fixed in four later baskets irrespective of AP choice
    years=[annual[bps,"all",str(y)] for y in core["YEARS"]]
    signed={str(y):r["gain"] for y,r in zip(core["YEARS"],years) if r["gain"]}
    return {
        "primary":scenario[full],"all_appearances_left_in_cash":primary_omit,
        "primary_down_years":[y for y,v in signed.items() if D(v)<0],
        "primary_48000_years":[y for y,v in signed.items() if D(v)>=48000],
        "fresh_88000_years":[y for y,r in zip(core["YEARS"],years) if r["fresh"] and D(r["fresh"])>=88000],
        "continuous_index":hold[int(bps)], "reset_index":annual[bps,"reset_index","2025"]["closing"],
        "cash":annual[bps,"cash","2025"]["closing"],
        "grid":{"combinations":len(pair),"priced":len(valid),"hits":len(good),
            "lower_hits":sum(D(r["year10_low"])>=520000 for r in valid.values()),
            "upper_hits":sum(D(r["year10_high"])>=520000 for r in valid.values()),
            "minimum":usd(min(wealth)) if wealth else None,
            "median_of_printed_cents":usd(median(wealth)) if wealth else None,
            "maximum":usd(max(wealth)) if wealth else None,
            "maximum_after_removing_NVDA":usd(max(nvda)) if nvda else None,
            "loss_of_qualifying_cases_by_issuer":dict(sorted(count_lost.items(),key=lambda v:(-v[1],v[0]))),
            "optional_exposure":optional},
        "strict_source_exclusion_fresh":{str(year):row for year,row in withheld[int(bps)].items()}}


def exposure(scenarios,removals):
    """Rebuild conditional counts without reading the lead's grouped output."""
    expected={}
    for bps in ("5","20"):
        pairs={k for k in scenarios if k[:2]==(bps,"pair")}
        whole,=[k for k in scenarios if k[:2]==(bps,"all")]
        hits={k for k in pairs if scenarios[k]["hit"]=="1"}
        priced={k for k in pairs if scenarios[k]["hit"]!=""}
        for key,summary in removals.items():
            if key[:4]!=whole:
                continue
            scope,ticker=key[4:]
            with_name={k for k in pairs if k+(scope,ticker) in removals}
            without=pairs-with_name
            values={k:removals[k+(scope,ticker)] for k in with_name}
            left={k for k,v in values.items() if v["removed_end"] and D(v["removed_end"])>=520000}
            omit=summary["removed_end"]
            metrics=(len(with_name),len(with_name&priced),len(with_name&hits),len(without),
                     len(without&priced),len(without&hits),sum(v["lost_hit"]=="1" for v in values.values()),
                     len((left & priced)-hits),len(left & hits),omit,summary["lost_hit"],
                     int(scenarios[whole]["hit"]=="0" and bool(omit) and D(omit)>=520000))
            fields=("with_cases with_complete with_hits without_cases without_complete without_hits "
                    "pairs_losing_hit pairs_gaining_hit pairs_still_above all_removed_end all_lost all_gained").split()
            expected[bps,scope,ticker]=dict(zip(fields,map(str,metrics),strict=True))
    return expected


def supplemental(scenario,annual,hold,withheld):
    """Secondary checks added after receipt of the report's complete column names."""
    dollar=core["dollars"]
    Q=core["Q"]
    years=core["YEARS"]
    rates,bands=core["raw"]()
    central=bands[0]
    assert not any(q is None for q in central.values()) # these files have 58 supplied marks
    cap=core["ENTRY"]
    reg={}
    dates=dict(core["OFFER_DATE"])
    for folder in ("early","middle","recent"):
        for r in rows(core["PRIOR"]/folder/"Selections.csv"):
            if r["ticker"]:
                dates[int(r["signal_year"])+1]=r["published"]
    def pct(q):
        return f"{D(q.numerator)/q.denominator*100:.9f}"
    for y,t in central:
        key=str(y),t
        seq=core["LEADERS"][y]
        reg[key]=dict(published=dates[y],start=core["last_close"](y-1).isoformat(),
            end=core["last_close"](y).isoformat(),rank=str(seq.index(t)+1) if t in seq else "",
            return_pct=pct(central[y,t]-1),low_pct=pct(bands[-1][y,t]-1),high_pct=pct(bands[1][y,t]-1))
    pos={}
    strict={}
    restrictions={2017:"CSC",2018:"FSLR",2022:"SBNY",2024:" ".join(core["LEADERS"][2024])}
    for bps in (5,20):
        b=str(bps)
        fee=Q(bps,10000)
        for case,ap,cnn in core["grids"]():
            choices={2016:tuple(ap),2023:tuple(cnn)}
            names={y:core["LEADERS"][y]+choices.get(y,()) for y in years}
            v=core["replay"](names,central,bps)
            k=(b,case," ".join(ap)," ".join(cnn))
            gains=[v[i+1]-v[i] for i in range(10)]
            fresh=[core["close"](cap,names[y],y,central,bps) for y in years]
            fresh_hits=[w>=88000 for w in fresh]
            scenario[k].update(annual_mean=dollar((v[-1]-cap)/10),monthly_mean=dollar((v[-1]-cap)/120),
                gain2025_pct=f"{float(gains[-1]/v[-2])*100:.5f}",cagr_pct=f"{(float(v[-1]/cap)**0.1-1)*100:.5f}",
                fresh_hits=str(sum(fresh_hits)),repeated_fresh=str(sum(a and z for a,z in zip(fresh_hits,fresh_hits[1:]))),
                annual_hits=str(sum(w>=48000 for w in gains)),loss_years=str(sum(w<0 for w in gains)),
                years_priced="10",fresh2023=dollar(fresh[7]),missing="",
                low_hit=str(int(D(scenario[k]["year10_low"])>=520000)),
                high_hit=str(int(D(scenario[k]["year10_high"])>=520000)))
            if case!="all":
                continue
            for y in years:
                drop=restrictions.get(y,"")
                data=withheld[bps].get(y,{})
                strict[b,str(y)]=dict(priced=str(len(names[y])-len(drop.split())),unpriced=drop,
                    known_proceeds=data.get("known",dollar(fresh[y-2016])),
                    needed_to_reach_88000=data.get("needed",""),fresh="" if drop else dollar(fresh[y-2016]),
                    continuing=dollar(fresh[0]) if y==2016 else "")
            for label in ("all","reset_index","cash"):
                opening=cap
                for i,y in enumerate(years):
                    holdings=names[y] if label=="all" else (("SP",) if label=="reset_index" else ())
                    total_fees=Q()
                    ending=Q() if holdings else opening
                    for t in holdings:
                        share=opening/len(holdings)
                        bought=(share-1)/(1+fee)
                        gross=bought*(rates[y] if t=="SP" else central[y,t])
                        charges=2+fee*(bought+gross)
                        net=gross*(1-fee)-1
                        total_fees+=charges
                        ending+=net
                        pos[b,label,str(y),t]=dict(budget=dollar(share),notional=dollar(bought),
                            fees=dollar(charges),net=dollar(net),gain=dollar(net-share))
                    annual_row=annual[b,label,str(y)]
                    assert annual_row["closing"]==dollar(ending)
                    target=40000+48000*(1+i)
                    annual_row.update(fees=dollar(total_fees),priced=str(len(holdings)),milestone=str(target),
                        cumulative_hit=str(int(ending>=target)),annual_hit=str(int(ending-opening>=48000)),
                        fresh_hit=str(int(D(annual_row["fresh"])>=88000)),missing="",needed="",
                        known_fresh=annual_row["fresh"],return_pct=f"{float((ending-opening)/opening)*100:.5f}")
                    opening=ending
    summary=read(root/"Summary.json")
    assert summary["slots"]==len(reg) and summary["unique_tickers"]==len({k[1] for k in reg})
    assert summary["nominal_USD_target"]==520000 and summary["unidentified_AP_names"]==2
    assert summary["original_five_unresolved"]==[2016,2023] and not summary["missing"]
    assert summary["real_trades"]==summary["monthly_or_withdrawal_observations"]==0
    for b,data in summary["costs_bps"].items():
        assert data["continuous_index_end"]==hold[int(b)]
        assert data["strict_decade_end"] is None and data["strict_priced_years"]==[y for y in years if y not in restrictions]
        for label in ("all","reset_index","cash"):
            assert data[label]["year10"]==annual[b,label,"2025"]["closing"]
            assert data[label]["annual_hits"]==[y for y in years if annual[b,label,str(y)]["annual_hit"]=="1"]
            assert data[label]["loss_years"]==[y for y in years if D(annual[b,label,str(y)]["gain"])<0]
            assert data[label]["fresh_hits"]==[y for y in years if annual[b,label,str(y)]["fresh_hit"]=="1"]
        for attr,col in (("pairs","year10"),("pairs_low","year10_low"),("pairs_high","year10_high"),("pairs_drop_best","drop_best")):
            amounts=[D(v[col]) for k,v in scenario.items() if k[:2]==(b,"pair")]
            assert data[attr]["hits"]==sum(x>=520000 for x in amounts)
            assert data[attr]["minimum"]==usd(min(amounts)) and data[attr]["maximum"]==usd(max(amounts))
            assert abs(D(data[attr]["median"])-median(amounts))<=D("0.005")
    return pos,strict,reg


def check():
    # No read from the candidate results until all independent outcomes exist.
    scenario,removals,annual,hold,withheld=core["rebuilt"]()
    groups=exposure(scenario,removals)
    pos,strict,reg=supplemental(scenario,annual,hold,withheld)
    keys="bps case ap cnn".split()
    items={"Scenarios.csv":compare(scenario,"Scenarios.csv",keys),
        "Removals.csv":compare(removals,"Removals.csv",keys+["scope","ticker"]),
        "Annual.csv":compare(annual,"Annual.csv",["bps","case","year"]),
        "Exposure.csv":compare(groups,"Exposure.csv",["bps","scope","ticker"]),
        "Withheld.csv":compare(strict,"Withheld.csv",["bps","year"]),
        "Positions.csv":compare(pos,"Positions.csv",["bps","case","year","ticker"]),
        "Register.csv":compare(reg,"Register.csv",["year","ticker"])}
    summaries={b:findings(b,scenario,removals,annual,hold,withheld) for b in ("5","20")}
    sequence=["ScoreLock.json","SourceLock.json","Receipt.json"]
    moment=dt.datetime.fromisoformat(seal["utc"])
    for name in sequence:
        record=read(root/name)
        assert dt.datetime.fromisoformat(record["utc"])>moment
        moment=dt.datetime.fromisoformat(record["utc"])
        for file,sig in record["sha256"].items():
            assert digest(root/file)==sig,file
    files=["LogicLock.json","rebuild.py","verify.py","../Freeze.json","../Plan.md",
           "../AP2015/Outcomes.csv","../CNN2022/Outcomes.csv","../Summary.json"] + ["../"+m for m in [*items,*sequence]]
    return {"reports":items,"findings":summaries,
            "sha256":{p:digest(h/p) for p in files}}


if __name__=="__main__":
    result=check()
    v1=read(h/"Match.v1.json")
    assert digest(h/"verify.v1.py")==v1["sha256"]["verify.py"]
    assert v1["findings"]==result["findings"] and v1["reports"]==result["reports"]
    result["v1_review"]={name:digest(h/name) for name in ("verify.v1.py","Match.v1.json")}
    path=h/"Match.json"
    if sys.argv[1:]==["--save"]:
        with path.open("x",encoding="utf-8") as out:
            json.dump(dict(utc=dt.datetime.now(dt.UTC).isoformat(),**result),out,indent=2)
            out.write("\n")
    else:
        recorded=read(path)
        recorded.pop("utc")
        assert result==recorded, "Replay differs from the recorded comparison"
    print(json.dumps(result["reports"]))
