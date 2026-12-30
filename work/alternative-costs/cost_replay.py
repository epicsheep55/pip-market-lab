"""Aggregate, diagnostic replay. Reads a numeric-only offline sample."""
from __future__ import annotations
from collections import Counter, namedtuple
from decimal import Decimal as D
from pathlib import Path
from statistics import median
import json
from cost_floor import model, fresh_mint_capacity

Row = namedtuple("Row", "cycle time pool price observed depth volume buys sells plan gas entry back impact bridge extension clear score quoted sniper")
def load():
    return [Row(*r) for r in json.loads(Path(__file__).with_name("screening-sample.json").read_text(encoding="utf8"))]

def report(r, *, mode="bridge", low=False, fee=50_000):
    # Ceiling to 0.0001 dollars on a 50,000-lamport fee, giving a $2 SOL price bin.
    sol = D(r.gas)*20000 - (2 if low else 0)
    return model(r.plan, sol, new_token=mode!="reuse", new_wsol=r.bridge and mode=="bridge",
                 token_2022=r.extension, quoted_in=r.entry, quoted_out=r.back, fee=fee)

def compact(x):
    return [round(float(y),5) for y in [min(x),median(x),max(x)]] if x else []

def compare(raw, group):
    print(group, len(raw), "pools",len({r.pool for r in raw}),"tickets",dict(Counter(r.plan for r in raw)))
    for mode in ("bridge","token","reuse"):
        models = [report(r, mode=mode) for r in raw]
        ceilings = [report(r,mode=mode,low=True,fee=5000) for r in raw]
        possible = [(r,m) for r,m in zip(raw,models) if m.immediate_cushion_ceiling>0]
        print(" ",mode, "best-case impossible",sum(m.immediate_cushion_ceiling<=0 for m in ceilings),
              "ceiling-fee possible",len(possible),
              "scaled quote also covers floor",sum(r.back*m.principal*1_000_000>=m.exit_minimum_raw*r.entry for r,m in possible),
              "exact size",sum(m.same_notional for r,m in possible))
        for metric in ["immediate_cushion_ceiling","quote_move_pct","trigger_first_pct","trigger_stop_pct"]:
            print("   ",metric,compact([getattr(m,metric) for _,m in possible]))

def walk(group, history):
    available = []
    for r in group:
        # Scanning marks are sparse and may never lead to an executable exit.
        seen=set()
        prices=[]
        for nxt in history:
            if (nxt.pool!=r.pool or not r.time<nxt.observed<=r.time+300 or
                    not r.time<nxt.time<=r.time+300 or nxt.observed in seen):
                continue
            seen.add(nxt.observed)
            prices.append((nxt.observed-r.time,(nxt.price/r.price-1)*100))
        if not prices:
            continue
        prices.sort()
        sample=[t for t,g in prices]
        horizon=sample[-1]>=240
        dense=horizon and max(b-a for a,b in zip([0]+sample,sample+[300]))<=90
        available.append((r,max(g for t,g in prices),min(g for t,g in prices),prices[-1][1], horizon,dense))
    print("5m observation, any / minute 4-5 / max 90s gap",len(available),
          sum(x[-2] for x in available),sum(x[-1]for x in available))
    for mode in ("bridge","token","reuse"):
        xs = [(x,report(x[0],mode=mode)) for x in available]
        print(mode,"first tier seen",sum(x[1]>=m.trigger_first_pct for x,m in xs),
              "break-even seen", sum(x[1]>=m.quote_move_pct for x,m in xs),
              "stop seen",sum(x[2]<=m.trigger_stop_pct for x,m in xs))
    print("max visible rise",compact([x[1]for x in available]))

def run():
    rows=load()
    assert len(rows)==3496 and min(r.cycle for r in rows)==700 and max(r.cycle for r in rows)==2124
    quotes=[r for r in rows if r.quoted]
    clear=[r for r in quotes if r.clear]
    assert len(quotes)==99 and len(clear)==23 and all(r.bridge and r.extension for r in clear)
    assert len(clear)==sum(r.clear for r in rows)
    print("Full sample",len(rows), "clear by size",Counter((r.plan,r.score)for r in clear))
    compare(quotes,"Quoted")
    compare(clear,"Clear")
    compare([r for r in clear if r.score>=8],"Eights")
    compare([r for r in clear if r.cycle>2060],"Current")
    compare([r for r in clear if r.cycle>2060 and r.score>=8],"Current eights")
    print("21,000-lamport buy fee, 50,000-lamport sale fee, five most recent 8-vote cases")
    for mode in ("bridge","token","reuse"):
        estimates=[report(r,mode=mode,fee=21_000) for r in clear if r.cycle>2060 and r.score==8]
        print(mode,"median cash hurdle for feasible exact-size cases",
              compact([v.quote_move_pct for v in estimates
                       if v.same_notional and v.immediate_cushion_ceiling>0]))
    print("Example at $62 SOL, $0.82 cap, USDC at par, 21,000-lamport buy")
    for plan, token, wrapped in ((".62",True,True),(".82",True,True),(".62",True,False),(".62",False,False)):
        x=model(plan,62,new_token=token,new_wsol=wrapped,fee=21_000)
        print(plan, "token/wrapped",token,wrapped,"principal/basis/cushion/stop/tier 1",x.principal,x.basis,
              x.immediate_cushion_ceiling,round(x.trigger_stop_pct,2),round(x.trigger_first_pct,2))
    for fee,exits in ((21_000,1),(21_000,3),(50_000,3)):
        print("native reserve limit",fee,exits,fresh_mint_capacity(exits=exits,fee=fee)[0])
    walk(clear,rows)
    gaps={}
    nonoverlap=[]
    for r in sorted(clear,key=lambda x:x.time):
        if r.time>=gaps.get(r.pool,0):
            nonoverlap.append(r)
            gaps[r.pool]=r.time+300
    print("Disjoint episodes",len(nonoverlap))
    walk(nonoverlap,rows)
if __name__=="__main__":
    run()
