"""PIP-292 second follow-up. Recheck annual report levels and the disputed selection."""
from pathlib import Path
import sys
import json
import itertools

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import compare as audit
import check as boundary
from compare import TEAM, PEER, equal, sheet, digest, index

PINS = {
    HERE/"Dispute.md": "9ca37b4eca855512ad2eca195c66f52171e3dc75fc59046a7c2c29ac2cf1368a",
    HERE/"compare.py":"a0c79f2c802ff65a531480317fcb0b3171a925c5ac6f7e246ec4565ef34e9573",
    HERE/"check.py":"4ebb59a4345d9f4a1f1567b3ddd6895ac3ebaf39edc43bb07283b479c6accfb0",
    TEAM/"early/Danaher.json":"284631b76b6b874ad62c02e41f333aa62e5f037093bc8dd5315e55074f6e0d06",
    TEAM/"early/Issuers.csv":"35b15dbd0c008e3aba0a8847a5277d646ac4a3ef86c77a7d0f3c6a4f267c05ed",
    TEAM/"middle/Counterexamples.csv":"3f71e7a1ad0112094688f91dff37c2ef436c974c32385c867f5f3f22714b14f8",
    TEAM/"middle/LaterChecks.csv":"b6357424e5c788ce7f727cfd61e228738d52f39abad44867384f76da25e37207",
    TEAM/"danaher/Receipt.json":"c3b1acb2ef104f71a977db47aa0aba5fdb86585d0845ccbf72cfe4708db1e6c8",
    TEAM/"danaher/Accounts.csv":"35c62ed57e29ed36c6757732c4397335050a426386aa43975a2ad0afddcb524a",
}

def combined(own, names, periods):
    examples = {}
    for q in sheet("Issuers",TEAM/"early"):
        k = (int(q["year"])+1,q["ticker"])
        # Early team also tries a larger full display unit.
        examples[k]=(float(q["opening_index"]),float(q["closing_index"]),float(q["display_unit"]),
                     float(q["display_unit"]),q["first_index_session"],q["filed"])
    for q in sheet("Counterexamples",TEAM/"middle")+sheet("LaterChecks",TEAM/"middle"):
        k = (int(q["signal_year"])+1,q["ticker"])
        examples[k]=(float(q["tsr_base"]),float(q["tsr_end"]),float(q["base_half_unit"]),
                     float(q["end_half_unit"]),q["roster_first_observed"],q["document_date"])
    for year, pairs in audit.LEVELS.items():
        for s,(a,b) in pairs.items():
            examples[year,s]=(a,b,.005,.005,None,None)
    assert len(examples)==27
    assert not {s for y,s in examples} & names
    result = []
    def top(x):
        return tuple(sorted(x,key=lambda s:(-x[s],s))[:5])
    for row in own:
        yr = row["year"]
        levels,full,dates = {},set(),{}
        for (year,s),(a,b,da,db,start,publication) in examples.items():
            if year!=yr:
                continue
            active=[t for t in periods if t["ticker"]==s and t["start_date"]<=row["signal"]<(t["end_date"] or "9999")]
            assert len(active)==1, (s,yr,active)
            inception = active[0]["start_date"]
            if start:
                assert start==inception and publication>row["effective"], (s,inception,start,publication)
            dates[s]=inception
            if inception<=row["begin"]:
                full.add(s)
            levels[s]=[100*((b+f*db)/(a-f*da)-1) for f in (-1.,0.,1.)]
            assert levels[s][0]>min(row["all_pct"].values())
        bank = levels.pop("SBNY",None)
        base = row["all_pct"]
        filtered = row["filtered_pct"]
        def additions(chosen,reference):
            orders = {top(reference|dict(zip(chosen,points,strict=True))) for points in itertools.product(*chosen.values())}
            assert len(orders)==1, (yr,orders)
            roster = orders.pop()
            return dict(selected=roster,displaced=sorted(set(reference)-set(roster)))
        both = additions(levels,filtered)
        both["missing_from_original"]=sorted(set(base)-set(both["selected"]))
        through={s:r for s,r in levels.items() if s in full}
        assert through
        result.append(dict(year=yr,outside=len(levels),all_year_members=len(through),inception=dates,
                           original_plus=additions(levels,base),filtered_plus=both,
                           outsider_full_only=additions(through,base),possible_bank=additions(levels|{"SBNY":bank},base) if bank else None))
    return dict(company_years=sum(r["outside"] for r in result),distinct_tickers=len({s for y,s in examples if s!="SBNY"}),
        full_membership=sum(r["all_year_members"] for r in result),
        full_only_conditional=sum(len(r["outsider_full_only"]["displaced"]) for r in result),
        original_plus_displaced=sum(len(r["original_plus"]["displaced"]) for r in result),
        filtered_plus_displaced=sum(len(r["filtered_plus"]["displaced"]) for r in result),
        rows=result)

def replay(own,periods,peer,values,names,groups):
    ref = json.loads((TEAM/"early/Danaher.json").read_bytes())
    prior = [d for d in values if "2015-12-31"<=d<="2016-12-30"]
    assert len(prior)==253
    ratio = lambda a,b,s:values[b][s]/values[a][s]
    first,last = prior[0],prior[-1]
    left,right=max(itertools.pairwise(prior),key=lambda ab:abs(ratio(*ab,"DHR")-1))
    inside = ratio(left,right,"DHR")
    full = ratio(first,last,"DHR")
    dhr=dict(dhr_percent=100*(full-1),interval_percent=100*(inside-1),
             excluding_one_interval_percent=100*(full/inside-1),issuer_percent=100*(2.23/2.-1),
             issuer_favorable_percent=100*(2.24/1.99-1))
    for k,v in dhr.items():
        assert abs(v-ref[k]) < 1e-8
    assert [left,right]==ref["largest_interval"]
    dhr.update(prior_sessions=len(prior),largest_interval=[left,right],issuer_nearest_rounding_upper=100*(2.235/1.995-1))
    rows = index(sheet("Accounts",TEAM/"danaher"),"sample","strategy","cost","start","months")
    spans=[(0,126),(0,60),(60,66),(120,6)]+[(k,n) for n in (12,16) for k in range(127-n)]
    summary = []
    matches = differences = hits = 0
    for sample,key in (("original","all_pct"),("filtered","filtered_pct")):
        before = {r["year"]:dict.fromkeys(r[key],.2) for r in own}
        selected = names if sample=="original" else names & boundary.included(periods,last)
        rank = peer.rank(values,selected,prior)
        assert tuple(before[2017])==tuple(rank[:5]) and "DHR" in rank[:5]
        after = before.copy()
        after[2017] = dict.fromkeys([s for s in rank if s!="DHR"][:5],.2)
        sixth_pct=100*(ratio(first,last,rank[5])-1)
        assert sixth_pct > dhr["issuer_favorable_percent"]
        dhr[sample]=dict(replacement=rank[5],sixth_pct=sixth_pct)
        for rule,cost in itertools.product(("drift","resize"),("standard","stress")):
            for i,n in spans:
                new=peer.replay(values,groups,rule,after,cost,i,n).account()
                old=peer.replay(values,groups,rule,before,cost,i,n).money
                target={12:88000,16:104000}.get(n)
                key=(sample,rule,cost,new["start"],str(n))
                comparison = dict(original=old,sensitivity=new["cash"],delta=new["cash"]-old,
                    complete_positions=new["closures"],fees=new["fees"],drawdown=new["drawdown"],end=new["end"],
                    target=target or "",original_hit=(old>=target) if target else "",
                    sensitivity_hit=(new["cash"]>=target) if target else "")
                equal(comparison,rows.pop(key))
                matches += 1
                differences += abs(new["cash"]-old)>1e-5
                hits += comparison["original_hit"]!=comparison["sensitivity_hit"]
                if (i,n) in ((0,126),(12,12)):
                    summary.append(dict(sample=sample,rule=rule,cost=cost,months=n,**comparison))
    assert not rows and matches==1840 and hits==0
    return dict(tests=matches,changed_cash=differences,changed_hits=hits,diagnostic=dhr,checks=summary,
                maximum_difference=audit.DIFF)

def main():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise RuntimeError("Use Python 3.12 -B -I -S")
    pins=audit.PINS|PINS
    assert all(digest(p)==h for p,h in pins.items())
    own=json.loads((HERE/"Rebuilt.json").read_bytes())["rows"]
    sys.path.insert(0,str(PEER))
    import replicate as peer
    values,names,groups,_=peer.prices_and_roster()
    periods=boundary.load(boundary.INTERVALS)
    outside=combined(own,names,periods)
    print({k:v for k,v in outside.items() if k!="rows"},flush=True)
    checked=replay(own,periods,peer,values,names,groups)
    result=dict(inputs={p.relative_to(audit.LAB).as_posix():h for p,h in pins.items()},script=digest(Path(__file__)),
                metadata_digest=boundary.PINS[boundary.INTERVALS],outsiders=outside,danaher=checked)
    print(boundary.save("Disputed.json",result))
    print(checked["tests"],checked["changed_cash"],checked["changed_hits"],checked["maximum_difference"])
    print([round(t["sensitivity"],2) for t in checked["checks"] if t["months"]==126])

if __name__=="__main__":
    main()
