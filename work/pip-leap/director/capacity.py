"""A necessary fee-reserve bound, independent of future prices and P&L.

Read only asset labels and clocks of frozen hypothetical observations. Never reads
or writes a wallet, app, quote or service. These are not candidate orders.
"""
from collections import Counter
from datetime import datetime,timezone,timedelta
from pathlib import Path
import csv,json,itertools

HERE=Path(__file__).resolve().parent
START=datetime(2025,1,1,tzinfo=timezone.utc)
GAS=10_000_000
KEEP=1_000_000
TOK=767_350
WRAP=754_475
RULES=("LAGGARD","RELATIVE","C04","C02")
ASSETS=frozenset(("BONK","JUP","ORCA","PYTH","RAY","SOL","WIF"))

def n_tokens(names):
    # Native SOL is the most favorable case, ignoring any extra output account.
    return len(set(names)-{"SOL"})

def fixed_lock(names,bridge,token):
    return int(bool(names))*bridge+n_tokens(names)*token

def capacity(fee,locked=0):
    # The last acceptance requires remaining gas after its entry fee and
    # any new deposit to cover 1,000,000 lamports plus three exit allowances.
    return max(0,(GAS-KEEP-2*fee-locked)//(2*fee))

def prefix(records,fee,bridge,token):
    cash=GAS
    used=set()
    for index,(clock,name) in enumerate(records):
        lock=(bridge if not used else 0)+(token if name!="SOL" and name not in used else 0)
        affordable=cash-fee-lock>=KEEP+3*fee
        cumulative=fixed_lock(used|{name},bridge,token)
        assert affordable==(index+1<=capacity(fee,cumulative))
        if not affordable:
            return index,(START+timedelta(hours=clock)).isoformat(),cash
        used.add(name)
        cash-=lock+2*fee
        assert cash==GAS-fixed_lock(used,bridge,token)-(index+1)*2*fee
    return len(records),None,cash

def bound(records,fee,bridge,token):
    amounts=Counter(name for _,name in records)
    names=sorted(amounts)
    n=len(records)
    p,blocked,left=prefix(records,fee,bridge,token)
    ceiling=0
    # Every feasible choice of a subset of the recorded observations must
    # draw from one of these name sets. This gives a hindsight capacity bound
    # using counts only. No outcome-based choice or replacement is modeled.
    for size in range(1,len(names)+1):
        for subset in itertools.combinations(names,size):
            available=sum(amounts[k] for k in subset)
            upper=min(available,capacity(fee,fixed_lock(subset,bridge,token)))
            ceiling=max(ceiling,upper)
    locks=fixed_lock(names,bridge,token)
    fees_max=(GAS-KEEP-locks)//(2*n+2)
    need=KEEP+locks+(2*n+2)*fee
    assert p<=ceiling<=n
    assert (need<=GAS)==(p==n)
    assert capacity(fees_max,locks)>=n>capacity(fees_max+1,locks)
    return {"sales":n,"token_accounts":n_tokens(names) if token else 0,
        "prefix":p,"first_unfundable_utc":blocked,"remaining_lamports_at_prefix":left,
        "upper_any_subset":ceiling,"locks_all_lamports":locks,
        "minimum_initial_lamports_all":need,"gap_lamports":max(0,need-GAS),
        "largest_constant_fee_per_side_all":fees_max}

def patient_upper(decisions,fee,temp):
    # One monthly decision permits at most one new position. A temporary
    # lock returned immediately is a peak funding test, not a recurring cost.
    available=GAS
    for k in range(decisions):
        if available<KEEP+temp+2*fee:return k
        available-=2*fee
    return decisions

def tests():
    assert capacity(50_000)==89
    assert capacity(50_000,WRAP+6*TOK)==35
    seq=[(2*j,"SOL") for j in range(95)]
    assert prefix(seq,50_000,0,0)[0]==89
    assert prefix(seq,50_000,WRAP,TOK)[0]==81
    assert patient_upper(100,50_000,WRAP)==82
    assert patient_upper(59,50_000,WRAP)==59
    # Exhaustive small sequences near the admission boundary to check
    # that a missed first expensive token can still allow a cheaper reuse.
    for tail in itertools.product(("SOL","BONK","JUP"),repeat=6):
        seq=[(2*j,"SOL") for j in range(70)]+[(140+2*j,v) for j,v in enumerate(tail)]
        b=bound(seq,50_000,WRAP,TOK)
        assert 70<=b["prefix"]<=b["upper_any_subset"]<=76

def main():
    tests()
    streams={r:[] for r in RULES}
    with (HERE/"validation/transfer-primary.csv").open(encoding="ascii",newline="") as f:
        for row in csv.DictReader(f):
            assert row["symbol"] in ASSETS
            streams[row["rule"]].append((int(row["buy"]),row["symbol"]))
    assert all(s==sorted(s) for s in streams.values())
    scenarios={
        "existing":(50_000,0,0),
        "bridge_existing":(50_000,0,TOK),
        "all_new":(50_000,WRAP,TOK),
        "optimistic_fees_new":(5_000,WRAP,TOK)}
    results={}
    for rule,rows in streams.items():
        table={case:bound(rows,*args) for case,args in scenarios.items()}
        assert table["all_new"]["prefix"]<=table["bridge_existing"]["prefix"]<=table["existing"]["prefix"]
        assert table["all_new"]["prefix"]<=table["optimistic_fees_new"]["prefix"]
        results[rule]=table
        print(rule,len(rows),[(k,x["prefix"],x["upper_any_subset"],x["largest_constant_fee_per_side_all"]) for k,x in table.items()])
    monthly={"months":59,"reserve_for_worst_monthly_path_lamports":KEEP+WRAP+59*100_000,
             "remaining_fee_reserve_after_59_round_trips":GAS-59*100_000,
             "capacity_with_immediately_returned_temporary_lock":patient_upper(100,50000,WRAP)}
    doc={"scope":"Hypothetical funding only. Fixed 10,000,000 lamports, no replenishment, no refunds except explicit monthly temporary lock. Cash, eligibility, prices and actual route unknown.",
         "assumptions":scenarios,"by_rule":results,"monthly":monthly}
    (HERE/"capacity.json").write_text(json.dumps(doc,indent=2)+"\n",encoding="utf-8")
if __name__=="__main__":main()
