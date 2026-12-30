"""Offline boundary and permutation checks. No requests."""
from pathlib import Path
import runpy, itertools, copy, json
HERE=Path(__file__).resolve().parent
s=runpy.run_path(str(HERE/'screen.py'))
time=s['clock']
stamp=s['rules']['stamp']
sha=s['sha']
S=s['second']
def check(x):
    if not x:raise AssertionError('Synthetic check failed')
def packet():
    ts=time('2026-12-30T17:38:30Z')
    d=dict(mode='entry',research_only=True,orders=0,is_open=True,in_window=True,server='Alpaca Trading Paper',feed='iex',currency='USD',
           symbols=s['roster'],client_sha256='fec77e622ad6f7f56da64dfc0cfc52adc0b5e2d86fe05c70460c2ec1c3d2c330',
           plan_sha256=sha(HERE/'Plan.md'),reader_sha256=sha(HERE/'reader.py'),quote_rules_sha256=sha(s['SOURCE']),
           started=stamp(ts-20*S),clock_utc=stamp(ts-18*S),clock_seen=stamp(ts-18*S),quote_start=stamp(ts-S),quote_seen=stamp(ts),
           news_start=stamp(ts-86418*S),news_seen=stamp(ts-5*S))
    base=dict(bp=99.875,ap=100.125,bx='V',ax='V',bs=10,z='C',c=['R'],t=stamp(ts-5*S))
    base['as']=30
    d['quote_page']={'quotes':{k:dict(base) for k in ('AAPL','GOOG','MSFT')}}
    row=dict(id=1,source='fiscal.ai',symbols=['MSFT'],created_at=stamp(ts-90*S),updated_at=stamp(ts-66*S))
    d['news_page']={'news':[row],'more':False}
    return d
def run():
    review=lambda v:s['inspect'](v,'entry')
    d=packet()
    a=review(d)
    check(a['picks']=={'all':'AAPL','tagged':'MSFT'} and len(a['passed'])==3)
    faults=[('ap',100.12500001),('t','2026-12-30T17:38:24.999999999Z'),('c',['R','U']),('bs',True),('bs',0),('ax','U'),('feed','sip'),('primary','XNYS'),('z','A'),('currency','EUR'),('S','NVDA')]
    for k,v in faults:
        q=copy.deepcopy(d)
        q['quote_page']['quotes']['AAPL'][k]=v
        check('AAPL' not in review(q)['passed'])
    for k,v in [('clock_utc','2026-12-30T17:37:59.999999999Z'),('clock_seen','2026-12-30T17:38:31Z'),('is_open',1),('orders',False),('feed','sip'),('news_seen','2026-12-30T17:38:30.1Z'),('news_start','2026-12-30T17:38:33Z')]:
        try:review({**d,k:v})
        except ValueError:continue
        raise AssertionError(k)
    a=d['news_page']['news'][0]
    b=dict(a,symbols=['AAPL'])
    values=[]
    for case in itertools.permutations([a,a,b]):
        news=review({**d,'news_page':{'news':list(case),'more':False}})['news']
        check(news['observed']==0 and news['duplicate_revisions']==1 and not news['complete_page'])
        values.append(news)
    check(all(x==values[0] for x in values))
    for case in [{'news':[a],'more':True},{'news':[a]*50,'more':False},{'news':[dict(a,source='other')],'more':False}]:
        check(review({**d,'news_page':case})['picks']['tagged'] is None)
    return {'pass':True,'quote_mutations':len(faults),'packet_mutations':7,'permutations':len(values),'page_holds':3}
if __name__=='__main__':print(json.dumps(run()))
