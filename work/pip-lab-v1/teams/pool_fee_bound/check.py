"""Independent rational fee bounds. Only reads the sealed local synthetic study."""
from collections import Counter
from fractions import Fraction as Q
from hashlib import sha256
from itertools import product
from math import ceil, floor
from pathlib import Path
import json
import sys

if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise SystemExit("Standalone Python 3.12 -I -S -B required")
base = Path(__file__).resolve().parent
def read(file, pin):
    raw = (base/file).read_bytes()
    assert sha256(raw).hexdigest()==pin
    return json.loads(raw)
seal = read("Seal.json","450b19fdbd3681069c2a4e09827ad95c17fdab9d5c0ecdadf7a400133afef2dc")
for name in ("Scope.md","grid.py"):
    assert sha256((base/name).read_bytes()).hexdigest()==seal[name]
fixture_hash = "abade88df30ae7208d7b9b02180aaf23c241a3a480f6ac4bc5faf09330d38e2c"
table = read("Fixture.json",fixture_hash)
sizes = [420000,620000,725690,817000]
charges = [0,5000,21000,50000]
tiers = [0,25,30,125]
modes = ["add","deduct"]
slot = Q(60*10**6,10**9)
both = 2*slot
chart = Q("1.007")

def ratio(b,s,mode):
    left = Q(b,10000)
    sale = 1-Q(s,10000)
    return sale/(1+left) if mode=="add" else sale*(1-left)

def rational(p,fee,b,s,mode):
    before_move = p*ratio(b,s,mode)
    gross = floor(chart*before_move)
    total = p+both*fee
    assert total.denominator==1
    # First whole receipt clearing the cash expense.
    rise = ceil(10000*(Q(floor(total)+1)/before_move-1))
    assert floor(before_move*(1+Q(rise-1,10000)))<=total<floor(before_move*(1+Q(rise,10000)))
    maxfee = ceil((gross-p)/both)-1
    if maxfee<0:
        assert gross<=p
        maxfee=None
    else:
        assert p+both*maxfee<gross<=p+both*(maxfee+1)
    return dict(gross=gross,net=gross-int(total),minbp=rise,maxfee=maxfee)

def key(*args):
    return "_".join(map(str,args))

def stable(p,fee,b,s,mode):
    return table[key(p,fee,b,s,mode)]

assert len(table)==512
agreements=Counter()
by_fee=Counter()
for p,n,b,s,k in product(sizes,charges,tiers,tiers,modes):
    actual = stable(p,n,b,s,k)
    assert all(type(x) is int for f,x in actual.items() if x is not None)
    assert actual==rational(p,n,b,s,k)
    agreements["rows"]+=1
    if actual["maxfee"] is not None and actual["gross"]-p==both*(actual["maxfee"]+1):
        agreements["network_successor_ties"]+=1
    if actual["net"]>0:
        by_fee[key(n,k)]+=1
    if actual["net"]==0:
        agreements["zero_net"]+=1
changes=[]
for p,n,b,s in product(sizes,charges,tiers,tiers):
    a=stable(p,n,b,s,"add")
    d=stable(p,n,b,s,"deduct")
    assert d["gross"]<=a["gross"] and d["minbp"]>=a["minbp"]
    if (a["net"]>0)!=(d["net"]>0):
        changes.append(dict(pair=key(p,n,b,s),add=a["net"],deduct=d["net"]))
    if a["minbp"]!=d["minbp"]:
        agreements["different_first_move_pairs"]+=1

def upper_fee(row):
    return row["maxfee"] if row["maxfee"] is not None else -1

def compare(prev,current):
    assert prev["gross"]>=current["gross"]
    assert prev["net"]>=current["net"]
    assert prev["minbp"]<=current["minbp"]
    assert upper_fee(prev)>=upper_fee(current)

cells=edges=0
frontier={}
for p,mode in product(sizes,modes):
    good=stable(p,21000,30,30,mode)
    bad=stable(p,21000,125,125,mode)
    above=ties=0
    left={}
    for b in range(30,126):
        line={}
        for s in range(30,126):
            row=rational(p,21000,b,s,mode)
            cells+=1
            compare(good,row)
            compare(row,bad)
            if b!=30:
                compare(left[s],row)
                edges+=1
            if s!=30:
                compare(line[s-1],row)
                edges+=1
            above+=row["net"]>0
            ties+=row["net"]==0
            line[s]=row
        left=line
    assert above==ties==0
    # A smaller fee at either end or both is hypothetical. Compare each
    # direction separately, with the other leg fixed to the 30 bp minimum.
    def max_rate(pair):
        return max((x for x in range(0,126)
                    if rational(p,21000,*pair(x),mode)["net"]>0), default=None)
    frontier[key(p,mode)] = dict(
        best=good,worst=bad,positive=above,ties=ties,
        max_buy_with_30_sale=max_rate(lambda x:(x,30)),
        max_sale_with_30_buy=max_rate(lambda x:(30,x)),
        max_equal_pool_rate=max_rate(lambda x:(x,x)),
        net_with_sale_dropped=stable(p,21000,30,0,mode)["net"],
        net_with_buy_dropped=stable(p,21000,0,30,mode)["net"],
        net_at_25=stable(p,21000,25,25,mode)["net"],
        net_with_credited_prices=stable(p,21000,0,0,mode)["net"])
assert cells==73728 and edges==145920

def cutoff(mode):
    effective=chart*ratio(30,30,mode)
    receipt_gain=floor(both*21000)+1
    principal=ceil(receipt_gain/(effective-1))
    assert floor(principal*effective)>principal+both*21000
    assert floor((principal-1)*effective)<=principal-1+both*21000
    return dict(effective=str(effective),required_principal=principal)

# Demonstrate the strictness of the sale and network fee tests.
assert floor(420000*Q("1.006"))==420000+both*21000
assert stable(420000,21000,0,0,"add")["minbp"]==61
assert stable(725690,21000,30,30,"add")["maxfee"]==5899
assert stable(725690,21000,30,30,"add")["gross"]==725690+both*5900
# This alternative moves the quote unit by 0.30% against USDC, outside the
# stable-unit inference. Network charges are held fixed in USDC here.
p=725690
quote_effect={}
for mode in modes:
    r=ratio(30,30,mode)
    extra=Q("1.003")
    usd_net=floor(p*chart*r*extra)-p-int(both*21000)
    assert usd_net>0
    quote_effect[mode]=usd_net
assert stable(620000,5000,30,30,"add")["net"]==5
assert stable(620000,5000,30,30,"deduct")["net"]==-1

report=dict(fixture=fixture_hash,cases=agreements,positive_by_network_and_mode=by_fee,
            changes=changes,rate_cells=cells,adjacent_checks=edges,frontier=frontier,
            strict_minimum_principal={mode:cutoff(mode) for mode in modes},
            quote_unit_plus_30bp_at_725690_fixed_network_dollars=quote_effect)
encoded=(json.dumps(report,indent=2,sort_keys=True)+"\n").encode("ascii")
target=base/"Checks.json"
if not target.exists():
    with target.open("xb") as output:
        output.write(encoded)
assert target.read_bytes()==encoded
print(sha256(encoded).hexdigest())
print(encoded.decode("ascii"))
