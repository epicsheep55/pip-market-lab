"""PIP-284. Keep conflicting monthly reports intact and compare their effects."""
from fractions import Fraction as F
from hashlib import sha256
from math import prod
from collections import defaultdict
import json
from study import FUNDS, START, ROOT, levels, month_ends, read, dump, highlights, CY
from bounds import decimal, capital, bill, exact

files = ["cash/MstyAlternative.csv","filings/NvdyAlternative.csv","control/YmaxAlternative.csv",
         "filings/returns.csv","control/returns.csv"]
dates = {s:("2023-10-31" if s=="NVDY" else "2024-10-31") for s in FUNDS}
nport = {s:{} for s in FUNDS}
references = {}
for name in files:
    for row in read(name):
        s,m = row["ticker"],row["date"][:7]
        assert m not in nport[s]
        if row["total_return_pct"]:
            nport[s][m] = 1+F(row["total_return_pct"])/100
            references[s,m] = row["source"]
half = F(1,20000)
illustrated = defaultdict(dict)
for s in FUNDS[:3]:
    labels = sorted(levels[s])
    for old,new in zip(labels,labels[1:]):
        x,y = F(levels[s][old]),F(levels[s][new])
        illustrated[s][new] = (y/x,(2*y-1)/(2*x+1),(2*y+1)/(2*x-1))
methods = ("chart_then_nport","nport","favorable_union")


def get(s,m,method):
    if s=="USD":
        return F(1)
    observed = nport[s].get(m)
    if method=="nport":
        return observed
    chart = illustrated[s].get(m)
    if method=="chart_then_nport":
        return chart[0] if chart else observed
    assert method=="favorable_union"
    upper = []
    if observed is not None:
        upper.append(observed+half)
    if chart is not None:
        upper.append(chart[2])
    return max(upper) if upper else None


def pct(f):
    return None if f is None else decimal(100*(f-1),8)


def compare():
    diffs = []
    for s in FUNDS[:3]:
        for m,(v,lo,hi) in illustrated[s].items():
            w = nport[s].get(m)
            if w is not None:
                assert w>0
            diffs.append(dict(ticker=s,month=m,illustration_pct=pct(v),nport_pct=pct(w),
                source=references.get((s,m)),nport_minus_chart_pp=None if w is None else decimal(100*(w-v),8),
                illustration_low_pct=pct(lo),illustration_high_pct=pct(hi),
                rounding_overlaps=None if w is None else bool(w+half>=lo and w-half<=hi)))
    assert len(diffs)==48
    dump("ReturnDifferences.csv",diffs)
    return dict(original_rows=len(diffs),paired=sum(x["nport_pct"] is not None for x in diffs),
                beyond_rounding=sum(x["rounding_overlaps"] is False for x in diffs),
                worst_by_pp=max((x for x in diffs if x["nport_pct"] is not None),
                                key=lambda x:abs(x["nport_minus_chart_pp"])))


def years():
    periods = [(s,"2024-10-31",12) for s in FUNDS[:3]]+[("NVDY","2023-10-31",12)]
    periods += [(s,START,12) for s in FUNDS]
    periods += [(s,"2025-10-31",6) for s in FUNDS[:3]]
    periods += [("SPYI","2025-12-31",4)]
    periods += [(s,"2025-04-30",6) for s in FUNDS[:3]]
    supplement={(r["ticker"],r["entry"],int(r["months"])):F(r["printed_pct"]) for r in read("SupplementPeriods.csv")}
    periods += list(supplement)
    assert len(periods)==len(set(periods))
    out = []
    for s,entry,n in periods:
        ends = list(month_ends(entry,n))
        if (s,entry,n) in supplement:
            printed = supplement[s,entry,n]
        elif entry==START:
            printed = F(CY[s])
        elif s=="SPYI":
            printed = F("3.97")
        else:
            original = next((r for r in highlights if r["ticker"]==s and r["end"]==ends[-1]
                             and r["start"][:7]==ends[0][:7]),None)
            printed = F(original["total_return_pct"]) if original else None
        path = [nport[s].get(x[:7]) for x in ends]
        base = [get(s,x[:7],methods[0]) for x in ends]
        complete = None not in path
        low = prod(x-half for x in path) if complete else None
        high = prod(x+half for x in path) if complete else None
        test = None
        if complete and printed is not None:
            ref = 1+printed/100
            test = bool(low<=ref+half and high>=ref-half)
        out.append(dict(ticker=s,entry=entry,end=ends[-1],months=n,
            printed_pct=None if printed is None else decimal(printed),original_path_pct=pct(prod(base)) if None not in base else None,
            nport_pct=pct(prod(path)) if complete else None, nport_low_pct=pct(low),nport_high_pct=pct(high),
            nport_rounding_matches_printed=test,missing_nport=sum(x is None for x in path)))
    dump("AlternativeYears.csv",out)
    return out


def path(method,case,start,n,cost,guard):
    symbols = (*FUNDS,"USD") if case=="hindsight" else ("NVDY",)
    untouched = cash = F(capital)*(1-cost)/(1+cost)
    paid,complete,annuity = F(0),0,F(0)
    first_below=first_short=missing=low=ceiling=None
    trace,checkpoints=[],{}
    for index,d in enumerate(month_ends(start,n),1):
        m=d[:7]
        factors = {s:get(s,m,method) for s in symbols}
        if None in factors.values():
            missing=m
            break
        winner = max(factors,key=factors.get)
        g = factors[winner]
        assert g>0
        before = cash*g
        draw = min(bill,max(F(0),before-guard))
        cash=before-draw
        paid+=draw
        untouched*=g
        annuity=annuity*g+1
        if guard==0:
            assert max(F(0),untouched-bill*annuity)==cash
        if first_below is None and cash<capital:
            first_below=m
        if first_short is None and draw<bill:
            first_short=m
        complete+=int(draw==bill)
        low = min((cash,m),low) if low else (cash,m)
        threshold=(untouched-capital)/annuity
        ceiling = min((threshold,m),ceiling) if ceiling else (threshold,m)
        trace.append(dict(series=method,case=case,entry=start,months=n,cost_bps=int(cost*10000),
            guard=guard,month=m,selected=winner,return_pct=pct(g),untouched=decimal(untouched),
            before=decimal(before),draw=decimal(draw),net_remaining=decimal(cash),max_level_this_close=decimal(threshold,8)))
        if index in (12,16,24):
            mark=dict(no_sales=decimal(untouched),full=complete,paid=decimal(paid),remaining=decimal(cash),
                low=decimal(low[0]),low_month=low[1],first_below=first_below,first_short=first_short,
                principal_and_all_checks=(complete==index and first_below is None),
                end_and_all_checks=(complete==index and cash>=capital))
            if case=="hindsight":
                mark.update(level_limit=exact(ceiling[0]),whole_cent_limit=(ceiling[0]*100//1)/100,
                            limiting_month=ceiling[1])
            checkpoints[str(index)]=mark
    return dict(missing=missing,checkpoints=checkpoints),trace


def main():
    sources=files+["study.py","bounds.py","Growth.csv","filings/highlights.csv","control/highlights.csv",
                  "RobustnessPlan.md","robustness.py","Challenge.json","Bounds.json","Summary.json","SupplementPeriods.csv"]
    gaps=[(s,m) for s in FUNDS[:3] for m in illustrated[s] if m not in nport[s]]
    out=dict(authorization=False,alternative_observations=True,decision_authority=False,
             input_sha256={f:sha256((ROOT/f).read_bytes()).hexdigest() for f in sources},
             missing_earlier_nport=gaps, paired=compare(),published_periods=years(),
             hindsight={},fund_sales={},overlapping_windows=[])
    older=json.loads((ROOT/"Bounds.json").read_text(encoding="utf-8"))["hindsight"]["central"]
    baseline=json.loads((ROOT/"Summary.json").read_text(encoding="utf-8"))["sales"]
    journal,windows=[],[]
    for m in methods:
        r, rows = path(m,"hindsight",START,16,F(0),0)
        journal.extend(rows)
        out["hindsight"][m]=r
        if m==methods[0]:
            for n in ("12","16"):
                p=r["checkpoints"][n]
                assert p["remaining"]==older[n]["net_remaining"] and p["no_sales"]==older[n]["untouched"]
        initial="2023-10-31"
        for cost_tag,rate in [("free",F(0)),("base",F(1,1000)),("higher",F(1,200))]:
            for guard in (0,capital):
                res, rows = path(m,"NVDY",initial,24,rate,guard)
                journal.extend(rows)
                out["fund_sales"][f"{m}_{cost_tag}_{guard}"]=res
                if m==methods[0]:
                    for n in ("12","16","24"):
                        a=res["checkpoints"][n]
                        b=baseline[cost_tag][str(guard)][n]
                        assert (a["remaining"],a["paid"])==(b["remaining"],b["withdrawn"])
        for h in (12,16):
            starts=[initial,*month_ends(initial,24-h)]
            ws=[]
            for start in starts:
                res,_=path(m,"NVDY",start,h,F(1,1000),0)
                ref=res["checkpoints"].get(str(h),{})
                ws.append(dict(series=m,entry=start,months=h,missing=res["missing"],
                    **{k:ref.get(k) for k in ("full","paid","remaining","low","low_month","first_below",
                                      "first_short","principal_and_all_checks","end_and_all_checks")}))
            windows.extend(ws)
            valid=[x for x in ws if x["missing"] is None]
            out["overlapping_windows"].append(dict(series=m,months=h,windows=len(ws),verified=len(valid),
                all_checks=sum(x["full"]==h for x in valid), terminal_pass=sum(x["end_and_all_checks"] for x in valid),
                strict_pass=sum(x["principal_and_all_checks"] for x in valid)))
    dump("AlternativeTiming.csv",journal)
    dump("AlternativeStarts.csv",windows)
    (ROOT/"Robustness.json").write_text(json.dumps(out,indent=2)+"\n",encoding="utf-8")
    print(len(journal),"monthly rows and",len(windows),"overlapping start summaries")


if __name__=="__main__":
    main()
