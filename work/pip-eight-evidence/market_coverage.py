"""Aggregate scanner review coverage. No wallet queries, external services or orders."""
from collections import Counter
from decimal import Decimal as D
from itertools import groupby
import time,sys
import native as n
from native import ok
import prior_warning as pw

LOCK='market-coverage-plan.json'
FILES=['MarketCoverage.md','market_coverage.py','test_market_coverage.py','prior_warning.py',
       'opening_cost.py','wallet_votes.py','replay.py']


def favorable():
    principal=D('.624')
    ok(D('.62')/D('.995')+D('.000001')<principal,'rounding')
    gap=principal*D('.12')-60*(D('.85')*D('0.001508950')+D('.000050000'))
    ok(gap==D('-.00507645'),'bound changed')
    return float(gap)


def measure(rows):
    c=Counter()
    last={}
    prior=0
    for cycle,entries in groupby(rows,key=lambda v:v['cycle']):
        ok(type(cycle)is int and cycle>prior,'order')
        prior=cycle
        seen=set()
        extra=False
        warned=False
        for v in entries:
            tag=v['tag']
            ok(tag not in seen and v['venue']in ('pump','ray','other') and v['side']in ('bridge','direct','other'),'row')
            seen.add(tag)
            marker=last.get(tag)
            repeat=marker is not None and marker[1]==v['pool'] and 1<=cycle-marker[0]<10
            last[tag]=(cycle,v['pool'])
            c['reviews']+=1
            supported=v['venue']=='pump'
            direct=v['side']=='direct'
            c['direct']+=int(direct)
            c['supported_direct']+=int(direct and supported)
            c['direct_migration']+=int(direct and v['migration'])
            c['other_venue']+=int(not supported)
            c['other_passed']+=int(not supported and (v['migration'] or v['approved']))
            c['tens']+=int(v['ten'])
            c['approved']+=int(v['approved'])
            small=supported and v['side']=='bridge' and 420000<=v['target']<=620000
            c['small']+=int(small)
            c['small_tens']+=int(small and v['ten'])
            c['small_approved']+=int(small and v['approved'])
            c['remaining']+=int(supported and not small)
            c['remaining_approved']+=int(supported and not small and v['approved'])
            if v['venue']=='ray' and repeat:
                c['repeats']+=1
                extra=True
            warned|=v['prior']
        c['cycles']+=1
        c['warned_cycles']+=int(warned)
        c['extra_cycles']+=int(extra and not warned)
    ok(c['reviews']==c['small']+c['other_venue']+c['remaining'] and
       c['warned_cycles']+c['extra_cycles']<=c['cycles'],'sum')
    return {k:c[k]for k in ('reviews direct supported_direct direct_migration other_venue other_passed '
                            'tens approved small small_tens small_approved remaining remaining_approved '
                            'cycles warned_cycles extra_cycles repeats').split()}


def verify():
    plan=n.read(LOCK)
    ok(plan['files']==n.hashes(FILES) and plan['time']<pw.MID,'plan changed')


def packet(j):
    verify()
    result=pw.report(j)['window']
    _,lo,hi,names,_=pw.inputs(j)
    prior=set(names)
    expected=[]
    for _,rows in groupby(n.read(f'repeat-window-{j}.json')['rows'],key=lambda x:x['cycle']):
        group=list(rows)
        for row in group:
            if lo<=row['t']<hi and row['eligible']:
                expected.append((row['cycle'],row['digest'],row['tag'],row['tag']in prior))
        prior.update(x['tag']for x in group if x['new'])
    return result,expected,n.hashes([LOCK,f'repeat-window-{j}.json',f'wallet-votes-{j}.json'])


def compact(r,prior):
    import wallet_votes as w
    t=w.p.evidence(r)
    v=w.reduce_one(r)
    ok(v['market'] and v['good'] and not v['watch'],'not active')
    amount=D(str(r['amount']))*1000000
    ok(amount==int(amount),'bad screening amount')
    return dict(tag=v['tag'],digest=v['hash'],cycle=v['cycle'],pool=w.p.pool_key(t),target=int(amount),
                venue={'pumpswap':'pump','raydium':'ray'}.get(t.dex_id,'other'),
                side={w.p.WSOL:'bridge',w.p.USDC:'direct'}.get(t.quote_mint,'other'),prior=prior,
                ten=v['ten'],approved=v['approved'],migration='MIGRATION'in v['y'])


def reconcile(rows,base,expected):
    keys=[(v['cycle'],v['digest'],v['tag'],v['prior'])for v in rows]
    ok(keys==expected,'wrong subset')
    data=measure(rows)
    ok(all(data[k]==base[k]for k in ('cycles','reviews','approved')) and
       data['warned_cycles']==base['affected'],'different cycles')
    return dict(**data,start=base['start'],end=base['end'])


def capture(j):
    from capture import journal,STATE
    orig,expected,dep=packet(j)
    names={(a,b):d for a,b,c,d in expected}
    lo,hi=pw.PERIODS[j]
    ok(time.time()>hi,'not ready')
    rows=[]
    for r in reversed(list(journal(STATE,lo))):
        key=r['cycle'],r['evidence_hash']
        if key in names:rows.append(compact(r,names[key]))
    totals=reconcile(rows,orig,expected)
    print(n.write(f'coverage-window-{j}.json',dict(rows=rows,files=dep,totals=totals)))
    print(totals)


def current():
    verify()
    windows=[]
    for j in pw.PERIODS:
        file=f'coverage-window-{j}.json'
        if not (n.ROOT/file).exists():continue
        orig,expected,dep=packet(j)
        doc=n.read(file)
        ok(doc['files']==dep and reconcile(doc['rows'],orig,expected)==doc['totals'],'summary mismatch')
        windows.append(doc['totals'])
    return dict(windows=windows,gap=favorable())


if __name__=='__main__':
    if sys.argv[1]=='seal':
        now=time.time()
        ok(now<pw.MID and not (n.ROOT/LOCK).exists(),'too late')
        print(n.write(LOCK,dict(time=now,files=n.hashes(FILES))))
    elif sys.argv[1]=='status':print(current())
    else:capture(int(sys.argv[1]))
