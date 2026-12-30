"""Diagnose whether the apparent mismatch is a single shared peak-to-trough episode."""
import json
import sys
from pathlib import Path
from model import ROOT, read_local, choose, january, month, simulate, fingerprint

def study(path):
    data,_=read_local(path)
    signals=[None]*13 + [choose(data,i) for i in range(13,len(data))]
    result=[]
    for rule in ("adaptive","equal"):
        for bps in (20,50,0):
            paths=[]
            for start in (1928,1929):
                t=january(start)
                s=simulate(data,t,360,rule,bps/10000,signals)
                w=s.wealth
                draw,peak,trough=min((w[j]/max(w[:j+1])-1,w.index(max(w[:j+1])),j) for j in range(1,361))
                paths.append(dict(start=start,peak=month(t+peak-1),trough=month(t+trough-1),
                                  drawdown=round(draw,10)))
            assert paths[0]["peak"]==paths[1]["peak"] and paths[0]["peak"] >= "192901"
            assert paths[0]["trough"]==paths[1]["trough"] and paths[0]["drawdown"]==paths[1]["drawdown"]
            result.append(dict(rule=rule,bps=bps,paths=paths))
    out=dict(observation="Shared market episode. Identical target weights at every rebalance after the second launch.",
             cases=result, script_sha256=fingerprint(Path(__file__)))
    (ROOT/"Ties.json").write_text(json.dumps(out,indent=2)+"\n",encoding="utf-8")
    print(result)

if __name__ == "__main__":
    study(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/".private"/"12_Industry_Portfolios_CSV.zip")
