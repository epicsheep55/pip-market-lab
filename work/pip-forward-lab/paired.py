"""Non-executable comparison of two watch-only ballot signals. Aggregates stay local."""
from dataclasses import dataclass
from collections import defaultdict,Counter
from bisect import bisect_left
from health_at import recent,open_state,LIVE
from forward import *
from dashboard.observations import _price
from dashboard.health import market_screen
from core.voting_engine import tally
from agents.strength import ORIGINAL
from agents.market import entry_signal,ENTRY_READY
from types import SimpleNamespace

LABELS=('neither','flow_only','smart_only','both')
HURDLE=(1+2*FEE*SOL/(723662*U))/GROSS-1
@dataclass(frozen=True)
class Reading:
    mint:str
    pool:str
    at:float
    reviewed:float
    mark:float
    votes:int
    vetted:bool
    ready:bool
    screened:bool
    cycle:int
def inputs(rows,left,right,counts):
    seen=set()
    for r in rows:
        if r is None:counts['file_issues']+=1;continue
        when=r.get('at')
        if type(when)not in(float,int)or not left<=when<right or r.get('source')!='live' or r.get('mode')!='live' or r.get('event')not in ('skip','approval'):continue
        counts['considered']+=1
        if r.get('reference_only')is not True or r.get('roster')!=ORIGINAL:
            counts['other']+=1
            continue
        try:
            q=_price(r,right,ORIGINAL)
            if (not q or not 0<=q.reviewed-q.at<=90 or type(r.get('cycle'))is not int
               or not isinstance(r.get('evidence_hash'),str)or r.get('faults')!=[]):
                counts['invalid_price_or_record']+=1;continue
            d=tally(r['votes'])
            if d.faults or list(d.vetoes)!=r['vetoes'] or d.yes!=r['yes'] or r.get('approved')is not False or r.get('entered')is not False:
                counts['invalid_ballot']+=1;continue
            xid=(r['cycle'],q.mint)
            if xid in seen:counts['duplicate']+=1;continue
            seen.add(xid)
            yes={z['agent']for z in d.votes if z['vote']=='YES'}
            bucket=2*int('WHALE_TRACKER' in yes)+int('VOLUME_ANALYST' in yes)
            if 'RUG_GUARD' not in yes:counts['contract_veto']+=1
            if 'MACRO_CHIEF' not in yes:
                counts['macro_veto']+=1
                msg=next(x['reason'] for x in d.votes if x['agent']=='MACRO_CHIEF').lower()
                if 'quote skipped after a failed safety' in msg or 'no verified recent independent sale' in msg:why='earlier_check'
                elif 'impact' in msg and ('1%' in msg or 'exceed' in msg):why='impact'
                elif 'unsupported' in msg:why='unsupported_route'
                elif 'round trip' in msg or 'immediate resale' in msg or 'round-trip' in msg:why='resale'
                elif msg.startswith('24h ')or msg.startswith('btc/sol'):why='macro_trend'
                else:why='other'
                counts['macro_'+why]+=1
            chart=entry_signal(SimpleNamespace(**r['evidence']))[0]==ENTRY_READY
            yield Reading(q.mint,q.pool,q.at,when,q.price,bucket,not d.vetoes,chart,market_screen(r)['met'],r['cycle'])
        except (KeyError,TypeError,ValueError,ArithmeticError,AttributeError):
            counts['bad_format']+=1
def summarise(rows):
    numeric=[x for x in rows if x is not None]
    n=len(rows)
    covered=len(numeric)
    hits=sum(x>HURDLE for x in numeric)
    return dict(sample=n,covered=covered,missing=n-covered,over_hurdle=hits,
         lower=hits/n if n else None,upper=(hits+n-covered)/n if n else None,
         rising=sum(x>0 for x in numeric),median=float(statistics.median(numeric))if covered else None)
def process(data,start,end):
    index=defaultdict(list)
    all_marks={}
    bad=set()
    group={scope:{k:[]for k in LABELS}for scope in ('all','risk_clear')}
    totals=Counter()
    review={k:Counter()for k in LABELS}
    for p in data:
        check(start<=p.reviewed<end and p.at<=p.reviewed)
        key=(p.mint,p.pool,p.at)
        if key in all_marks and all_marks[key]!=p.mark:bad.add(key)
        all_marks[key]=p.mark
        index[key[:2]].append(p)
        a=review[LABELS[p.votes]]
        a['n']+=1;a['risk_clear']+=int(p.vetted)
        a['chart_and_risk_clear']+=int(p.vetted and p.ready)
        a['reference_screen']+=int(p.screened)
    for arr in index.values():arr.sort(key=lambda z:(z.at,z.reviewed,z.cycle))
    free={}
    totals['conflicts']=len(bad)
    for p in sorted(data,key=lambda x:(x.reviewed,x.cycle,x.mint)):
        if p.reviewed+1080>end:
            totals['too_late']+=1;continue
        if free.get(p.mint,0)>p.reviewed:
            totals['too_close']+=1;continue
        free[p.mint]=p.reviewed+1200
        quote=None
        records=index[(p.mint,p.pool)]
        i=bisect_left(records,p.reviewed+900,key=lambda z:z.at)
        for j in range(i,len(records)):
            z=records[j]
            if z.at>p.reviewed+1080:break
            if z.reviewed>p.reviewed+1080:continue
            if (p.mint,p.pool,z.at)not in bad and (p.mint,p.pool,p.at)not in bad:
                quote=D(str(z.mark))/D(str(p.mark))-1
            break
        group['all'][LABELS[p.votes]].append(quote)
        if p.vetted:group['risk_clear'][LABELS[p.votes]].append(quote)
    summary={scope:{k:summarise(v) for k,v in d.items()}for scope,d in group.items()}
    check(len(data)==totals['too_close']+totals['too_late']+sum(v['sample']for v in summary['all'].values()))
    return dict(start=start,end=end,observed=len(data),hurdle=float(HURDLE),counts=review,spacing=totals,followup=summary)
def footprint_pair():
    return {p:digest(ROOT/p) for p in ('pair.md','paired.py','health_at.py','locked.json',
          'test_pairs.py','../pip-next/dashboard/health.py','../pip-next/dashboard/observations.py',
          '../pip-next/core/voting_engine.py','../pip-next/agents/strength.py','../pip-next/core/storage.py')}
def main(which):
    base=verify();check(open_state(base['when']))
    if which=='freeze':
        check(time.time()<START)
        print(save(ROOT/'paired_lock.json',dict(at=time.time(),files=footprint_pair())))
        return
    if which=='preview':start=int(time.time()-1200);end=int(time.time())
    else:
        s=load(ROOT/'paired_lock.json')
        check(s['at']<START and s['files']==footprint_pair())
        start=START if which=='a'else MID
        end=STOPS[which]
        check(time.time()>end)
    counts=Counter()
    data=list(inputs(recent(LIVE),start,end,counts))
    summary=process(data,start,end)
    summary['input_status']=counts
    check(open_state(base['when']))
    print('Ballots',len(data),dict(counts),summary['counts'],summary['spacing'])
    if which!='preview' and data:print(save(ROOT/('paired-'+which+'.json'),summary))
if __name__=='__main__':main(sys.argv[1])
