"""Describe dependencies among recorded voters. No requests or new ballots."""
from collections import Counter
import sys,time
import native as n
from native import ok
import morning as m
import wallet_votes as w
from prior_warning import MID,END

QUOTES={'LIQUIDITY_WARDEN','MACRO_CHIEF','SNIPER_EXEC','EXIT_MANAGER'}
MUST={'RUG_GUARD','DEV_WATCHER','MIGRATION','POSITION_SIZER'}
EXTRA={'WHALE_TRACKER','VOLUME_ANALYST','X_SENTIMENT','TG_SCANNER'}
LOCK='vote-barriers-plan.json'
FILES=['vote_barriers.py','VoteBarriers.md','test_vote_barriers.py','wallet_votes.py','morning.py','prior_warning.py']


def counts(items):
    ok(QUOTES|MUST==m.MANDATORY==w.p.REQUIRED and QUOTES|MUST|EXTRA==set(m.ROLE),'voter list')
    out=Counter()
    seen=set()
    for r in items:
        if r['watch'] or not r['market'] or not r['good']:continue
        key=r['cycle'],r['tag']
        ok(key not in seen,'duplicate ballot')
        seen.add(key)
        y=set(r['y'])
        ok(len(y)==len(r['y']) and y<=set(m.ROLE),'vote roster')
        missed=MUST-y
        supported=not missed and len(y&EXTRA)>=2
        ok(supported==r['lead'] and (r['reason']=='clear')==r['clean'],'review mismatch')
        ok(not r['approved'] or (supported and QUOTES<=y and r['clean']),'approval mismatch')
        out['total']+=1
        out['approved']+=int(r['approved'])
        if supported:
            out['base']+=1
            out['base_clear' if r['clean'] else 'impact' if r['reason']=='impact' else 'other']+=1
        if not r['clean']:continue
        out['clear']+=1
        if missed:
            out['required']+=1
            out['holder']+=int(missed=={'DEV_WATCHER'})
        elif not supported:
            out['optional']+=1
        elif not r['approved']:
            out['held']+=1
    ok(out['total']==len(seen) and out['base']==out['base_clear']+out['impact']+out['other'] and
       out['clear']==out['required']+out['optional']+out['base_clear'] and
       out['base_clear']==out['held']+out['approved'],'overlap')
    return {k:out[k]for k in 'total base impact other base_clear clear required holder optional held approved'.split()}


def report():
    plan=n.read(LOCK)
    ok(plan['files']==n.hashes(FILES) and plan['time']<MID,'different definitions')
    parts=[j for j in (3,4) if (n.ROOT/f'follow-prices-{j}.json').is_file()]
    if not parts:return None
    j=max(parts)
    w.report(j)
    stop=MID if j==3 else END
    packet=n.read(f'replay-{j}.json')
    ok(packet['through']>=stop,'unfinished observation')
    active=[v for v in n.read(f'wallet-votes-{j}.json')['rows']
            if m.START<=v['t']<stop and v['market'] and v['good'] and not v['watch']]
    known,_,hi,_,_=m.parts()
    ref=[(z['cycle'],z['digest'],z['t'],z['yes'],z['approved']) for z in known if z['stage']=='market' and z['t']<stop]
    compare=[(z['cycle'],z['hash'],z['t'],len(z['y']),z['approved']) for z in active if z['t']<hi]
    ok(hi>=stop and ref==compare,'overnight counts differ')
    periods=[]
    for a,b in [(m.START,MID),(MID,END)][:j-2]:
        periods.append(dict(start=m.local(a),end=m.local(b),**counts(v for v in active if a<=v['t']<b)))
    total=counts(active)
    ok(all(sum(x[k]for x in periods)==v for k,v in total.items()),'period counts differ')
    return dict(periods=periods,total=total)


if __name__=='__main__':
    if sys.argv[1]=='seal':
        now=time.time()
        ok(now<MID and not (n.ROOT/LOCK).exists(),'late')
        print(n.write(LOCK,dict(time=now,files=n.hashes(FILES))))
    else:print(report())
