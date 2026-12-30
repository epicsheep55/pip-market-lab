"""Independent analysis of explicitly supplied Holding normalized receipts.

No network, order, or source file access. A partial prefix reports coverage,
never a return. Unknown evidence cannot fund an acquisition or a liquidation.
"""
from depth_contract import LABELS,TOKENS,bind,scheduled
from depth_bounds import Interior,Unsupported,P,CAP,LAM,positive,need
from fractions import Fraction as F
from math import ceil
from collections import Counter

names=('WSOL',)+TOKENS
fees=dict(low=(5000,0),reuse=(50000,0),deposit=(50000,767350))


def accounting(amount):
    need(positive(amount) and amount<2**64,'output range')
    change=amount-P
    # Largest integer f strictly below the zero-paid-return fee limit.
    upper=ceil(F(change,2)/LAM)-1 if change>0 else None
    terms={}
    for label,(per,locked) in fees.items():
        purchase=P+(per+locked)*LAM
        reserve=per*LAM
        total=purchase+reserve
        terms[label]=dict(entry=purchase,reserve=reserve,cap_ok=purchase<=CAP,
                          min_cover=ceil(total),strict_positive=total//1+1,
                          gain=amount-total,cents=(amount-total)/10000)
    if upper is not None:
        assert 2*upper*LAM<change<=2*(upper+1)*LAM
    return dict(gross=change,fee_room=upper,terms=terms)


def time_gate(a,b):
    need(positive(a['bank'])and positive(b['bank']),'bank missing')
    delta=b['clock']-a['clock']
    if a['slot']==b['slot']:
        need(a==b and delta==0,'different bank states at same slot')
    else:
        target=scheduled(b['slot'])-scheduled(a['slot'])
        need(target>0 and b['bank']>a['bank'] and abs(delta-target)<=120,'calendar mismatch')
    return delta


def timetable():
    for i in range(2,10):
        yield 'same',f'{i}a',f'{i}a'
        yield 'short',f'{i}a',f'{i}b'
        if i<9:
            yield 'next',f'{i}a',f'{i+1}a'
    yield 'full','2a','9b'


def path(asset,info,buy=True):
    src,dst=('USDC',asset) if buy else (asset,'USDC')
    return Interior.from_pool(info['pools'][asset+'-USDC'],src,dst)


def position(frames,asset,mode,left,right):
    rec=dict(asset=asset,kind=mode,origin=left,end=right)
    if left not in frames:
        return dict(rec,status='awaiting entry')
    start=frames[left]
    try:
        rec['held']=path(asset,start).exact(P)
    except Unsupported:
        return dict(rec,status='unsupported entry')
    if right not in frames:
        return dict(rec,status='awaiting endpoint')
    end=frames[right]
    try:
        rec['elapsed']=time_gate(start,end)
        sold=path(asset,end,False).exact(rec['held'])
    except Unsupported as issue:
        return dict(rec,status='unsupported exit',issue=str(issue))
    if mode=='same':
        need(sold<P,'positive unchanged reverse')
    return dict(rec,status='modeled',output=sold,**accounting(sold))


def summarize(rows,final):
    groups={}
    index={(r['origin'],r['kind']):r for r in rows}
    for kind in ('same','short','next','full'):
        group=[r for r in rows if r['kind']==kind]
        priced=[r for r in group if r['status']=='modeled']
        observations=dict(planned=len(group),support=Counter(r['status']for r in group),
                          priced=len(priced))
        if final:
            for cost in ('gross',*fees):
                amounts=[r['gross']if cost=='gross'else r['terms'][cost]['gain']for r in priced]
                observations[cost]=dict(mean=F(sum(amounts),len(amounts))if amounts else None,
                    positive=sum(v>0 for v in amounts),ties=sum(v==0 for v in amounts))
            assert observations['gross']['positive']>=observations['low']['positive']>=observations['reuse']['positive']>=observations['deposit']['positive']
        groups[kind]=observations
    changes=[]
    for i in range(2,9):
        a=index[f'{i}a','short']
        b=index[f'{i}a','next']
        if 'output'in a and 'output'in b:
            assert a['held']==b['held']
            changes.append(b['output']-a['output'])
    overlap=dict(planned=7,matched=len(changes))
    comparison=None
    if final:
        overlap.update(next_higher=sum(v>0 for v in changes),tied=changes.count(0),
                       short_higher=sum(v<0 for v in changes),
                       mean=F(sum(changes),len(changes))if changes else None)
        if groups['short']['priced']==8 and groups['full']['priced']==1:
            shorts=[index[f'{i}a','short']for i in range(2,10)]
            long=index['2a','full']
            assert long['held']==shorts[0]['held']
            once=long['terms']['reuse']['gain']
            summed=sum(r['terms']['reuse']['gain']for r in shorts)
            gross_delta=long['output']+7*P-sum(r['output']for r in shorts)
            fee_savings=14*50000*LAM
            assert once-summed==gross_delta+fee_savings
            comparison=dict(delta=gross_delta+fee_savings,gross=gross_delta,saved=fee_savings,
                            once=once,shorts=summed)
    return dict(phases=groups,common=overlap,long_minus_eight=comparison)


def check(authorized):
    frames,hashes=bind(authorized)
    need(set(frames)<=set(LABELS[2:]),'exclude first pair')
    for k,row in frames.items():
        if row['clock'] is not None:
            need(-60<=row['clock']-scheduled(k)<92,'receipt outside feasible clock')
    all_in=len(frames)==16
    output={}
    for coin in names:
        rows=[position(frames,coin,mode,a,b)for mode,a,b in timetable()]
        assert len(rows)==24
        summary=summarize(rows,all_in)
        if all_in:
            summary['rows']=rows
        output[coin]=summary
    return dict(digests=hashes,complete=all_in,results=output,
                assumptions='Synthetic price-only schedule. Clock, source and eligibility depend on upstream attestations. Existing accounts unverified.')
