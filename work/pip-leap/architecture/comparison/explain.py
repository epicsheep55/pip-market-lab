"""Separate cost and missing-exit diagnostics. Imports the original read-only comparison."""
from sample import BASE,dig,require,dump,uns,ORIGIN,SLOTS,safety,TEAMS,write
from compare import ARM_KEYS,export_csv
from collections import Counter, defaultdict
from statistics import mean
import math

EXPECTED='100a5f67030d79f169b1e29a6864f26b3a1bac2d06cd9c8eca949a5fd28c1582'
def check_lock():
    meta=uns((BASE/'explanation-lock.json').read_bytes())
    require(meta['original']==safety() and ORIGIN<meta['before_first_due']<ORIGIN+900)
    require(meta['design']==EXPECTED==dig((BASE/'Explanation.md').read_bytes()))

def eq(x,y):
    require(math.isclose(x,y,rel_tol=3e-11,abs_tol=2e-10),'difference changed')

def metric(k,rows):
    grouped=defaultdict(list)
    for r in rows:
        if r['status']=='priced':
            grouped[r['slot']].append(r[k])
    return mean(mean(q) for q in grouped.values()) if grouped else None

def part(rows,kind):
    result=defaultdict(list)
    for r in rows:
        if r['status']!='no_peer':result[r['slot']].append(r)
    def mean_option(x):
        return mean(x) if x else None
    unknown=[];contribution=[];empty=0;count=0;marked=0
    for slot,group in result.items():
        done=[m['net'] for m in group if m['status']=='priced']
        count+=len(group);marked+=len(done)
        empty+=int(not done)
        unknown.append((len(group)-len(done))/len(group))
        contribution.append(math.fsum(done)/len(group))
    weight=mean_option(unknown)
    known=mean_option(contribution) if marked else None
    threshold=-known/weight if weight and known is not None else None
    curve={str(k):known+weight*k if known is not None else None for k in (-5,-1,1,5)}
    if known is not None and not weight:eq(metric('net',rows),known)
    if threshold is not None:eq(known+weight*threshold,0)
    return dict(planned_pairs=count,priced_pairs=marked,planned_starts=len(result),
         unpriced_starts=empty,skipped_peer=len(rows)-count,unknown_weight=weight,
         observed_component=known,required_missing=threshold,scenarios=curve)

def describe(rows,kind):
    cash=kind in ('cash','score10','score11','score12')
    arm=[r for r in rows if r['comparison']==kind]
    unique=set()
    for r in arm:
        key=r['slot'],r['category']
        require(key not in unique);unique.add(key)
        if r['status']!='priced':
            require(all(r[k]is None for k in ('drift','gross','net','stress')))
            continue
        eq(r['net'],.998*r['gross']-(.2 if cash else 0))
        eq(r['stress'],.995*r['gross']-(.5 if cash else 0))
        if cash:
            require(r['drift']+1e-10>=r['gross'] and r['gross']+1e-10>=r['net'])
            eq(r['net'],r['focal_net'])
            eq(r['reference_net'],0)
        else:
            eq(r['net'],r['focal_net']-r['reference_net'])
            eq(r['stress'],r['net']*.995/.998)
    drift,gross,net,stress=(metric(k,arm) for k in ('drift','gross','net','stress'))
    dec=None
    if net is not None and cash:
        spread=drift-gross
        allowance=gross-net
        eq(drift-spread-allowance,net)
        eq(allowance, .2*(1+gross/100))
        dec=dict(move=drift,spread_effect=spread,allowance=allowance,net=net,
            zero_cost_sale_pct=(100*gross)/(100+gross) if gross>-100 else None)
    return dict(arm=kind,relative=not cash,net=net,before=gross,stress=stress,
                costs=dec,attrition=part(arm,kind))

def overlap(rows):
    index={}
    for r in rows:
        key=r['slot'],r['symbol']
        require(key not in index,'duplicate cleared symbol')
        index[key]=r
    adjacent=[];same_base=0;identical=0
    for ((i,s),r) in index.items():
        next_item=index.get((i+1,s))
        if not next_item:continue
        same_base+=1
        if r['later_at']is None:continue
        delta=next_item['stamp']-r['later_at']
        require(delta>=0,'out-of-order price')
        same=delta==0
        identical+=int(same)
        adjacent.append(dict(slot=i,team=r['team'],symbol=s,end=r['later_at'],start=next_item['stamp'],seconds=delta,
                             same=same,bid_disputed=same and r['later_bid']!=next_item['bid']))
    return dict(repeated_symbols=same_base,eligible=len(adjacent),identical_times=identical,
        disputed=sum(t['bid_disputed']for t in adjacent),
        closest=min((t['seconds']for t in adjacent),default=None)),adjacent

def summarize(ledger,clear):
    info,same=overlap(clear)
    studies=[describe(ledger,k)for k in ARM_KEYS]
    return dict(prices=info,studies=studies),same

if __name__=='__main__':
    import sys
    from compare import evidence
    check_lock()
    n=int(sys.argv[1])
    ledger,trace,clear,reads=evidence(n)
    summary,detail=summarize(ledger,clear)
    print(summary['prices'])
    for s in summary['studies']:
        if s['arm']in ('cash','10vs9'):
            print(s['arm'],s['net'],s['costs'],s['attrition'])
    if n==SLOTS:
        loc=BASE/'explained';loc.mkdir(exist_ok=True)
        write(loc/'Explanation.json',dump(summary))
        write(loc/'Boundaries.csv',export_csv(detail))
