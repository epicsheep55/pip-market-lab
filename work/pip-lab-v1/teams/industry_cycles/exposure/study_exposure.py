"""Cash-matched comparisons, separate from the initial research conclusion."""
import csv
import json
import math
import sys
from pathlib import Path
from statistics import median
DIR=Path(__file__).resolve().parent
sys.path.insert(0,str(DIR.parent))
from model import ROOT, fingerprint, read_local, january, choose, simulate, stats

def run(origin):
    seal=json.loads((DIR/"Protocol.json").read_text())
    assert seal["plan_sha256"] == fingerprint(DIR/"Plan.md")
    assert seal["initial_summary_sha256"] == fingerprint(ROOT/"Summary.json")
    rows,desc = read_local(origin)
    signals,flat=[None]*13,[None]*13
    for t in range(13,len(rows)):
        n=sum(math.prod(1+x for x in rr)>1 for rr in zip(*rows[t-13:t-1]))
        q=n*min(3,n)/36
        assert math.isclose(sum(choose(rows,t)),q,abs_tol=1e-14)
        signals.append((q/12,)*12)
        flat.append((1/16,)*12)
    with (ROOT/"Starts.csv").open(encoding="utf-8") as f:
        adaptive={(int(r["cost_bps"]),int(r["start"])):[float(r["ending"]),float(r["max_drawdown"]),int(r["fixed_count"])]
                  for r in csv.DictReader(f) if r["rule"]=="adaptive"}
    tables, output, pivots=[],[],[]
    for bps in (20,50,0):
        full={}
        for name,w in (("same",signals),("constant",flat)):
            table=[]
            for year in range(1928,1997):
                begin=january(year)
                keep=simulate(rows,begin,360,"adaptive",bps/10000,w)
                pay=simulate(rows,begin,360,"adaptive",bps/10000,w,"fixed")
                assert keep.wealth[:241]==pay.wealth[:241]
                k=stats(keep)
                ref=adaptive[(bps,year)]
                rec=dict(bps=bps,strategy=name,start=year,terminal=round(k["ending"],2),
                         drawdown=round(k["max_drawdown"],10),
                         payments=sum(x>0 for x in pay.payouts),
                         retained=pay.wealth[-1]>=pay.wealth[240],
                         active_higher=ref[0]>k["ending"],active_shallower=ref[1]>k["max_drawdown"],
                         active_more_paid=ref[2]>sum(x>0 for x in pay.payouts))
                table.append(rec)
            full[name]=table
            tables.extend(table)
            output.append(dict(bps=bps,strategy=name,starts=len(table),
                        median_terminal=median(r["terminal"] for r in table),
                        median_drawdown=median(r["drawdown"] for r in table),
                        worst_drawdown=min(r["drawdown"] for r in table),
                        all_120=sum(r["payments"]==120 for r in table),
                        retained_120=sum(r["payments"]==120 and r["retained"] for r in table),
                        active_higher=sum(r["active_higher"] for r in table),
                        active_shallower=sum(r["active_shallower"] for r in table),
                        active_more_paid=sum(r["active_more_paid"] for r in table)))
        pairs=list(zip(full["same"],full["constant"],strict=True))
        pivots.append(dict(bps=bps,same_higher=sum(a["terminal"]>b["terminal"] for a,b in pairs),
                      same_shallower=sum(a["drawdown"]>b["drawdown"] for a,b in pairs),
                      same_more_paid=sum(a["payments"]>b["payments"] for a,b in pairs)))
    with (DIR/"Cases.csv").open("w",encoding="utf-8",newline="") as f:
        writer=csv.DictWriter(f,tables[0])
        writer.writeheader()
        writer.writerows(tables)
    verdict=all(median(v[0] for (fee,y),v in adaptive.items() if fee==case["bps"])>case["median_terminal"]
                and sum(v[2]==120 for (fee,y),v in adaptive.items() if fee==case["bps"])>case["all_120"]
                for case in output if case["strategy"]=="same" and case["bps"]!=0)
    result=dict(exploratory=True,selection_advantage=verdict,cases=output,same_vs_constant=pivots,
                code_sha256=fingerprint(Path(__file__)),cases_sha256=fingerprint(DIR/"Cases.csv"))
    (DIR/"Results.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2))

if __name__=="__main__":
    assert sys.version_info[:2]==(3,12)
    run(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/".private"/"12_Industry_Portfolios_CSV.zip")
