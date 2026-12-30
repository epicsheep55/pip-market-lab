"""Adversarial price-only benchmark from eight original signals. No external requests."""
from pathlib import Path
from fractions import Fraction as F
from itertools import combinations, permutations
from statistics import mean
import csv,json,hashlib

base=Path(__file__).resolve().parents[3]
source=base/"outputs/Pip-Markets/Eight.csv"
with source.open(encoding="utf-8-sig",newline="") as f:
    events=list(csv.DictReader(f))
assert len(events)==8 and len({r["snapshot_utc"] for r in events})==1
assert {r["yes"] for r in events}=={"10","11"} and all(r["wait"]=="0" and F(r["minimum_usdt"])>F(".82") for r in events)
returns={r["symbol"]:100*(F("0.998")*F(r["bid"])/F(r["ask"])-1) for r in events}
groups={v:[r["symbol"] for r in events if r["yes"]==v] for v in ("11","10")}
A,B=groups["11"],groups["10"]
assert len(A)==len(B)==4
def avg(group):
    return mean(returns[k] for k in group)
gap=avg(A)-avg(B)
wins=[sum(returns[x]>returns[y] for x,y in zip(A,b)) for b in permutations(B)]
partitions=[avg(g)-avg(set(returns)-set(g)) for g in combinations(returns,4)]
assert set(wins)=={2} and len(wins)==24
assert len(partitions)==70 and sum(v>=gap for v in partitions)==31
print(json.dumps(dict(scope="One time, all passed. Price-only sensitivity, no eligible matched quote pairs.",
    snapshot=events[0]["snapshot_utc"],sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
    net_pct={k:float(avg(v)) for k,v in groups.items()},difference_pp=float(gap),
    bijections=len(wins),strict_wins_of_four=sorted(set(wins)),
    all_unrestricted_partitions=len(partitions),partition_gaps_at_least_observed=sum(v>=gap for v in partitions),
    gap_omitting_one_symbol_pp={k:float(avg(set(A)-{k})-avg(set(B)-{k})) for k in returns}),
    sort_keys=True,indent=2))
