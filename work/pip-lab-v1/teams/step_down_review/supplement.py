"""Post-release descriptive verification only. The original study and its result remain sealed."""
from pathlib import Path
from types import SimpleNamespace
from collections import Counter
from decimal import Decimal
import runpy,json,sys
here=Path(__file__).resolve().parent
r=SimpleNamespace(**runpy.run_path(str(here/'review.py')))
m=r.m
need=r.need
pin='00c032454873d5d87d648f20904a0385e02b4862b85101e8a15889035cb7fc94'

def checked(path,sha):
    r.verify(path,sha)
    return json.loads(path.read_bytes())

def bounds(case,ticket,fresh):
    # Decimal cash calculations distinct from the replay's integer gates.
    price=Decimal(ticket)/100
    scale=10**11
    fee=Decimal(0 if case=='free' else '0.0030645')
    dep=Decimal('0.04624177275') if fresh and case in ('standard','stress') else Decimal(0)
    total=price+fee+dep
    factor=Decimal({'free':'1.0','existing':'0.995','standard':'0.995','stress':'0.985'}[case])
    reverse=Decimal(int(price*factor**2*10**6))/10**6
    threshold=int((total*Decimal('0.85')+fee)*10**6)
    need(10*total<=8 and total<=Decimal('0.8') and reverse-2*fee>=price*Decimal('0.95'))
    need(min(reverse,price*Decimal('0.97'))-fee>total*Decimal('0.85'))
    return dict(debit=int(total*scale),failures_at_start=[],largest_stopping_micro=threshold,
                minimum=int(total*10*scale),reverse=int(reverse*scale),setup=int(dep*scale))

def extras(account,trace,case,policy,grids):
    turns=0
    retry,blocked=None,None
    events=0
    ts=account['trades']
    for i,t in enumerate(ts):
        k=(t['exit']-r.bars.START)//3600
        grid=grids[t['symbol']]
        t['next_open']=grid.o[k]
        t['trigger_low']=grid.l[k-1] if t['reason']=='stop' else None
        if i and ts[i-1]['ticket']==42 and t['ticket']==62:turns+=1
    for when,code,cash,history,symbol,errors in trace:
        if code!='selected' or not errors:continue
        need(errors==('ten_percent',))
        events+=1
        if policy=='fixed': continue
        fresh=symbol not in history
        small=bounds(case,42,fresh)
        full=bounds(case,62,fresh)
        need(full['debit']<=cash<full['minimum'])
        if retry is None:
            retry=dict(cash=cash,decision=when,fresh=fresh,minimum_42=small['minimum'],
                       minimum_62=full['minimum'],symbol=symbol)
        if cash<small['minimum'] and blocked is None:
            blocked=dict(cash=cash,decision=when,failed=['equity'],minimum=small['minimum'],symbol=symbol)
    counts={tag:dict(available=0,cap=0,equity=s['blocked'],mark=0,reverse=0)
            for tag,s in account['sizes'].items()}
    need(events==counts['62']['equity'])
    if retry is not None:need(account['first_attempt']==retry['decision'])
    account.update(beats_cash=account['cash']>800000000000,eligible_fallback=events,failures=counts,
                   first_blocked_42=blocked,first_retry=retry,transitions_to_62=turns)

def main():
    need(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    receipt=checked(here/'Match.json',pin)
    r.guard(receipt['method'],receipt['lead_method'])
    own=checked(here/'Replay.json',receipt['replay'])
    with r.SOURCE.open('rb')as source: grids,_=r.bars.ingest(source,3600,pin=r.CSV)
    need(all(g.seen==len(g) for g in grids.values()))
    schedules={w:list(m.schedules(grids,(a-r.bars.START)//3600,(b-r.bars.START)//3600))for w,(a,b)in r.WINDOWS.items()}
    summary=Counter()
    for key,act in own['accounts'].items():
        window,case,rule,policy=key.split('/')
        finish=(r.WINDOWS[window][1]-r.bars.START)//3600
        a,trace=r.ledger.simulate(grids,schedules[window],finish,case,rule,policy,origin=r.bars.START)
        need(r.encoded(a)==r.encoded(act))
        need(r.sha(trace)==own['pairs'][key.rsplit('/',1)[0]]['trace_sha'][policy])
        extras(act,trace,case,policy,grids)
        summary['accounts']+=1
        summary['trades']+=len(act['trades'])
        summary['decisions']+=len(trace)
    thresholds={c:{str(t)+'_'+('new' if new else 'repeat'):bounds(c,t,new)
                for t in (42,62) for new in (False,True)} for c in m.TERMS}
    summary['thresholds']=sum(len(t)for t in thresholds.values())
    pairs={}
    breakdown={}
    for k,p in own['pairs'].items():
        a,b=[own['accounts'][k+'/'+s]for s in ('fixed','fallback')]
        delta=lambda field:b[field]-a[field]
        summary['pairs']+=1
        summary['worse' if p['delta_terminal']<0 else 'same' if p['delta_terminal']==0 else 'improved']+=1
        summary['restored']+=int(p['restored'])
        pairs[k]=dict(additional_hours=delta('duration_hours'),additional_sales=delta('sold'),
                      additional_stops=delta('stops'),change=delta('closing'),improved=p['improves'],
                      profitable=p['profitable'],reached_100=p['enough_sales'],restored=p['restored'])
        gap=delta('sales')-delta('principal')
        need(gap-delta('fees')-delta('deposits')==delta('closing')==p['delta_terminal'])
        breakdown[k]=dict(proceeds_less_principal=gap,added_fixed_fees=delta('fees'),
                          added_deposits=delta('deposits'),change=delta('closing'))
    summary.setdefault('improved',0)
    expected=dict(accounts=own['accounts'],baseline_matches=own['baseline']['accounts'],
                  improved_both=own['robust_improvement'],initial=8*10**11,input=r.CSV,
                  inventory={k:dict(absent=len(g)-g.seen,rows=g.seen)for k,g in grids.items()},
                  original=r.PREVIOUS,pairs=pairs,scale=10**11,seal=receipt['lead_method'],thresholds=thresholds)
    release=checked(r.LEAD/'Results.json',receipt['lead'])
    need(r.encoded(expected)==r.encoded(release),'descriptive fields differ')
    result=dict(match=pin,method=r.digest(here/'supplement.py'),post_release=True,
                all_fields_equal=True,canonical_sha=r.sha(expected),counts=dict(summary),
                scale=10**11,breakdown=breakdown)
    print('supplement',r.save('Supplement.json',result),result['counts'])
if __name__=='__main__':main()
