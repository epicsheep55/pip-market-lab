"""Availability at existing observations. No provisional prices or returns."""
from fractions import Fraction
from collections import Counter
from pathlib import Path
import json,runpy,hashlib
HERE=Path(__file__).resolve().parent
P=HERE.parent
S=runpy.run_path(str(P/'screen.py'))
C=runpy.run_path(str(P/'contrast/evaluate.py'))
core=set(S['roster'])-set(S['review'])
need=S['need']
clock=S['clock']
def issuer(symbol):return 'Alphabet' if symbol in ('GOOG','GOOGL') else symbol
def manual(file):
    d=json.loads((P/file).read_bytes())['observed']
    need(d['research_only']and d['orders']==0 and d['open'] is True and d['feed']=='IEX' and not d['trade_candidates'],'Unexpected source')
    need(len(d['rows'])==21 and {x['symbol']for x in d['rows']}==set(S['roster']),'Roster')
    passed=[]
    for r in d['rows']:
        if r['status']!='research price':
            need(not {'ask','bid'}.intersection(r),'Unavailable price retained')
            continue
        need(r['symbol'] in core,'Listing')
        age=clock(d['seen_utc'])-clock(r['source_utc'])
        bid,ask=Fraction(r['bid']),Fraction(r['ask'])
        need(0<=age<=5*10**9 and r['age_ms']==age//10**6 and 0<bid<ask and
             20000*(ask-bid)<=25*(ask+bid),'Bad price')
        passed.append(r['symbol'])
    need(len(passed)==d['research_prices'],'Count')
    return d['seen_utc'],set(passed)
def counts(items,pool):
    changes=[{'still_passing':sorted(a&b),'ceased':sorted(a-b),'became':sorted(b-a),'neither':len(pool-(a|b))}
             for a,b in zip(items,items[1:])]
    return {'sample':len(pool),'n':len(items),'per_name':{x:sum(x in keys for keys in items)for x in sorted(pool)},
            'observations':[sorted(x)for x in items],'passed_records':sum(map(len,items)),
            'always_observed':sorted(set.intersection(*items)),'ever_passed':sorted(set.union(*items)),
            'changes':changes,'passes_with_follow_up':sum(map(len,items[:-1])),
            'no_longer_passing':sum(len(x['ceased'])for x in changes)}
def calculate():
    a,b,c=S['select'](),C['calculate'](),S['inspect'](S['load']('Exit.json'),'exit')
    observations=[(a['seen'],set(a['passed'])),(b['asof'],set(b['groups']['regular']['symbols'])),
                  (c['seen'],set(c['passed'])),manual('ManualCheck.json'),manual('FinalRead.json')]
    times=[x[0]for x in observations]
    ticks=[clock(t)for t in times]
    need(len(core)==18 and ticks==sorted(set(ticks))and len(ticks)==5,'Window')
    names=[x[1]for x in observations]
    need(all(x<=core for x in names),'Unsupported ticker')
    return {'research_only':True,'orders':0,'observations_utc':times,'elapsed_ns':ticks[-1]-ticks[0],
            'tickers':counts(names,core),'issuer_proxy':counts([set(map(issuer,z))for z in names],set(map(issuer,core))),
            'fingerprints':{p:hashlib.sha256((P/p).read_bytes()).hexdigest()for p in
                             ['Entry.json','Exit.json','contrast/Observed.json','ManualCheck.json','FinalRead.json']}}
if __name__=='__main__':print(json.dumps(calculate(),sort_keys=True,indent=2))
