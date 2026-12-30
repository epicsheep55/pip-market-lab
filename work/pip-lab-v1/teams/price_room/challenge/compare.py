"""Post-score PIP-190 comparison against the complete publication tables."""
from collections import Counter
from datetime import datetime,UTC
from pathlib import Path
import runpy
import sys
import json
import csv
import io

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
s=runpy.run_path(str(HERE/"sources.py"))
lab,read,sha,save,require,START,H,P=[s[k] for k in ("LAB","checked","sha","save","require","START","HOUR","P")]
decode=lambda path:json.loads(read(path))
counts=Counter()


def check_seal(write):
    require(sha(read(HERE/"Independent.json"))=="4d9b1f0bb9657b4bc5e571eab5857858305cbc6797485aafa41c554cfe248217",
            "wrong input history")
    for d,doc in ((ROOT,"Receipt.json"),(HERE,"Independent.json")):
        for n,digest in decode(d/doc)["sha256"].items():
            read(d/n,digest)
    names=("compare.py","Independent.json","../Receipt.json")
    hashes={name:sha(read(HERE/name)) for name in names}
    if write and not (HERE/"ComparisonSeal.json").exists():
        save("ComparisonSeal.json",dict(sha256=hashes,utc=datetime.now(UTC).isoformat()))
    require(decode(HERE/"ComparisonSeal.json")["sha256"]==hashes,"comparison seal")
    return sha(read(HERE/"ComparisonSeal.json"))


def verify(group,expected,found,where=""):
    require(type(expected) is type(found),group+" type "+where)
    if isinstance(expected,dict):
        require(expected.keys()==found.keys(),group+" fields "+where)
        for k in expected:
            verify(group,expected[k],found[k],where+"."+str(k))
    elif isinstance(expected,list):
        require(len(expected)==len(found),group+" length "+where)
        for n,(a,b) in enumerate(zip(expected,found,strict=True)):
            verify(group,a,b,where+"."+str(n))
    else:
        require(expected==found,f"{group} {where} expected {expected!r} found {found!r}")
        counts[group]+=1


def table(name,fields,rows):
    def key(row):
        return tuple(str(row[x]) for x in fields)
    if name.endswith(".csv"):
        actual=list(csv.DictReader(io.StringIO(read(ROOT/name).decode("ascii"))))
        rows=[{k:"" if v is None else str(v) for k,v in row.items()} for row in rows]
    else:
        actual=decode(ROOT/name)
    require(len(set(map(key,rows)))==len(rows),"nonunique published identifier")
    verify(name,sorted(rows,key=key),sorted(actual,key=key))


def coverage(own,proto,markets,prior):
    output={}
    for key,entry in own["calendars"].items():
        group,number,phase=key.split("|")
        arm=int(number)
        where=0 if phase=="validation" else 1
        period=list(s["PERIODS"][group][where:where+2])
        left,right=entry["start"],entry["end"]
        gaps=[dict(decision=g["decision"],missing_price_utc=g["hour"],prefix=g["position"],
                   reason=g["reason"],symbol=g["name"]) for g in entry["gaps"]]
        views=(right-left)//(6*H)
        if gaps and gaps[-1]["reason"]=="unresolved":
            views=1+(gaps[-1]["decision"]-left)//(6*H)
        bars=markets[group]
        ticker,=[sym for sym in bars if sym.startswith("SOLUS")]
        a,b=left+H,right-H
        first,last=bars[ticker][a][0],bars[ticker][b][0]
        passive=dict(entry=a,sale=b,entry_hex=first.hex(),sale_hex=last.hex(),ratio_hex=(last/first).hex(),
                     intervening_gaps=sum(t not in bars[ticker] for t in range(a+H,b,H)))
        adverse=sum(row[3]=="stop" and bars[row[1]][row[4]][0]/bars[row[1]][row[0]+H][0]<.85
                    for row in prior[key]["rows"])
        output[key]=dict(group=group,id=arm,phase=phase,period=period,rule=proto["arms"][arm-1],
                         start=left,end_exclusive=right,gaps=gaps,sol=passive,worse_opens=adverse,
                         source_status=prior[key]["status"],canceled=sum(g["reason"]=="canceled" for g in gaps),
                         unresolved=sum(g["reason"]=="unresolved" for g in gaps),reviews=views,
                         **{k:entry[k] for k in ("closed","prefix","scheduled","status","stops","timed")})
    return output


def bracket(row,sol):
    def limits(mode):
        x=row[mode]
        return dict(cap=x["cap"],at_cap=x["at"],at_next=x["beyond"] if x["cap"] is not None else None,
                    at_zero=row["total"] if mode=="cash" else min(row["total"],row["total"]-sol))
    cap=row["budget"]["cap"]
    bad=row["budget"]["beyond"]
    block=dict(available=bad["available"],cash=bad["cash_before"],decision=bad["blocked_decision"],
               index=bad["closed"],required=bad["required"])
    funding=dict(cap=cap,first_block=block,first_failed_fee=0 if cap is None else cap+1)
    return dict(base=row["total"],n=row["n"],cash=limits("cash"),cash_and_sol=limits("joint"),
                funded_cash_cap=row["affordable_cash"],funded_joint_cap=row["affordable_joint"],funding=funding)


def detailed(key,b,f,r,account):
    rate=account["rates"][b]
    total=r["arithmetic_net"]
    fee=int(f)
    h=r["sol_net"]
    gross=account["rates"]["0"]["full"]["total"]
    funded,reduced=r["funded"],r["removed_funded"]
    return dict(key=key,bp=int(b),f=fee,n=r["n"],base=rate["full"]["total"],net=total,sol=h,
                best=r["best_positive"],trim_n=r["removed_n"],trim_net=r["removed_net"],wins=r["wins"],
                losses=r["losses"],flat=r["flat"],debits=r["arithmetic_purchases"],credits=r["arithmetic_proceeds"],
                funded_cash=funded["ending_cash"],trim_funded_cash=reduced["ending_cash"],
                first_block=funded["blocked_decision"],first_block_cash=funded.get("cash_before"),
                arithmetic_end=START+total,fixed_total=2*fee*r["n"],proportional_total=gross-rate["full"]["total"],
                wins_both=int(total>max(0,h)),trim_wins_both=int(r["removed_net"]>max(0,h)),
                trim_first_block=reduced["blocked_decision"],sol_end=START+h)


def joint(pair,b,row):
    main,trim=row["full"],row["omitted"]
    return dict(pair=pair,bp=int(b),at_least_100=main["at_least_100"],budget_cap=main["budget"],cap=main["cash"],
                funded_joint_cap=main["affordable_joint"],joint_cap=main["joint"],
                qualifying_cap=main["affordable_joint"] if main["at_least_100"] else None,
                trim_at_least_100=trim["at_least_100"],trim_budget_cap=trim["budget"],trim_cap=trim["cash"],
                trim_funded_joint_cap=trim["affordable_joint"],trim_joint_cap=trim["joint"],
                trim_qualifying_cap=trim["affordable_joint"] if trim["at_least_100"] else None,
                with_best_test_cap=row["survives_removal"] if trim["at_least_100"] else None)


def compare():
    seal=check_seal(False)
    proto=s["authenticate"]()
    own,accounts,pairs=(decode(HERE/(name+".json")) for name in ("Sources","Accounts","SameRule"))
    markets={g:s["market"](g)[0] for g in s["SYMBOLS"]}
    prior=decode(lab/"teams/skip_ceiling/Bounds.json")
    c=coverage(own,proto,markets,prior)
    verify("Coverage.json",c,decode(ROOT/"Coverage.json"))
    sales,grid,envelope,witness=[],[],[],[]
    for key,account in accounts.items():
        for t in account["trades"]:
            d,sym,at,reason,op,exit_open,ratio,z,l,m,h=t
            low=markets[key.split("|")[0]][sym][at][1].hex()
            sales.append(dict(key=key,decision=d,symbol=sym,entry=d+H,sale=at,reason=reason,principal=P,
                              entry_hex=op,sale_open_hex=exit_open,sale_low_hex=low,ratio_hex=ratio,
                              worse_open=int(reason=="stop" and float.fromhex(ratio)<.85),
                              base_0=z,base_10=l,base_20=m,base_50=h))
        for b,rate in account["rates"].items():
            main,cut=rate["full"],rate["omitted"]
            envelope.append(dict(key=key,bp=int(b),n=main["n"],base=main["total"],best=rate["best"],
                                 sol=rate["sol"],budget_cap=main["budget"]["cap"],cap=main["cash"]["cap"],
                                 joint_cap=main["joint"]["cap"],trim_cap=cut["cash"]["cap"],
                                 trim_joint_cap=cut["joint"]["cap"]))
            witness.append(dict(key=key,bp=int(b),best=rate["best"],sol=rate["sol"],
                                removed_decision=rate["first_best_decision"],original=bracket(main,rate["sol"]),
                                trim=bracket(cut,rate["sol"])))
        for b,cases in account["named"].items():
            for f,row in cases.items():
                grid.append(detailed(key,b,f,row,account))
    combined=[joint(k,b,r) for k,group in pairs.items() for b,r in group.items()]
    table("Envelope.json",["key","bp"],envelope)
    table("Boundaries.json",["key","bp"],witness)
    table("Sales.csv",["key","decision"],sales)
    table("Grid.csv",["key","bp","f"],grid)
    table("Joint.json",["pair","bp"],combined)
    summary=decode(ROOT/"Summary.json")
    for w in ["validation","later"]:
        grouped=[v for k,v in c.items() if k.endswith(w)]
        coverage_counts={k:sum(v[k] for v in grouped) for k in
                         ("canceled","closed","prefix","scheduled","stops","unresolved","worse_opens")}
        verify("Summary.coverage",dict(classification=own["summary"][w],counts=coverage_counts,
               eligible_sales=sum(v["closed"] for v in grouped if v["status"]=="ELIGIBLE")),
               summary["coverage"][w])
        rows=[]
        for b in (0,10,20,50):
            for fee in (0,310,3100,6200):
                subset=[v for v in grid if v["key"].endswith(w) and v["bp"]==b and v["f"]==fee]
                rows.append(dict(bp=b,f=fee,accounts=len(subset),positive=sum(x["net"]>0 for x in subset),
                    joint=sum(x["wins_both"] for x in subset),
                    budget_failures=sum(x["funded_cash"] is None for x in subset),
                    funded_joint=sum(x["wins_both"] for x in subset if x["funded_cash"] is not None),
                    funded_joint_without_best=sum(x["trim_wins_both"] for x in subset if x["trim_funded_cash"] is not None)))
        verify("Summary.by_period",rows,summary["by_period"][w])
    for k in accounts:
        historical={label:{"hindsight_max":prior[k][label]["best_net"],"hindsight_sales":prior[k][label]["best_count"],
                           "original_net":prior[k][label]["all_net"]} for label in ("standard","higher")}
        verify("Summary.eligible",dict(prior=historical,n=c[k]["closed"],stops=c[k]["stops"],
                                       worse_open=c[k]["worse_opens"]),summary["eligible"][k])
    for k in pairs:
        named={}
        where={}
        for name,b,f in (("free",0,0),("lower",10,310),("standard",20,3100),("higher",50,6200)):
            record,=[row for row in combined if row["pair"]==k and row["bp"]==b]
            named[name]={col:record[col] is not None and f<=record[col]
                         for col in ("cap","joint_cap","qualifying_cap","with_best_test_cap")}
        for label in ("cap","joint_cap","qualifying_cap","trim_qualifying_cap","with_best_test_cap"):
            where[label]=sorted(v["bp"] for v in combined if v["pair"]==k and v[label] is not None)
        verify("Summary.same_basket_and_rule",dict(named=named,winning_basis_points_with_no_fixed=where),
               summary["same_basket_and_rule"][k])
    require(seal==check_seal(False),"comparison changed")
    result=dict(matched=dict(counts),total_matched=sum(counts.values()),disagreements=0,
                inputs=seal,unit="verified published scalar values including repeated scenario fields")
    print(save("Comparison.json",result),result)


if __name__=="__main__":
    command,=sys.argv[1:]
    if command=="seal":
        print(check_seal(True))
    elif command=="check":
        compare()
    else:
        raise ValueError("seal or check")
