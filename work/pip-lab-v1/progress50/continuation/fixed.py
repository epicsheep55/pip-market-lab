"""Keep unchanged entries and available first-day results. Materialize no new balances."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'timing'))
from prices import *
FROM_TIMING='9e79d83db732aeb56612865ec1b79cb31ba66a8ed747a76cd9a2d0cfda5cc3f9'
HERE2=Path(__file__).resolve().parent
MICS=(0,200,310,3100)
DAY=24*v.H
def frozen():
    assert data(ROOT/'Calendar.json')==inputs()
    assert hashed(ROOT/'Agreement.json')==FROM_TIMING
    assert data(ROOT/'Agreement.json')['source']['timing/Receipt.json']==hashed(ROOT/'Receipt.json')
    assert data(ROOT/'Receipt.json')['prices']==hashed(ROOT/'Prices.json')
    p=data(ROOT/'Prices.json')
    assert p['program']==hashed(ROOT/'prices.py') and p['ledger']==hashed(ROOT/'Opportunities.csv')
    assert hashed(DIR/'Choices.json')=='7bdaf5692e663f6916ecd00ddd54e6e339e4dc4dec0a7c1f9578b4bd63147098'
    assert data(DIR/'Choices.json')['lists']==hashed(DIR/'Choices.csv')
    assert data(DIR/'Receipt.json')['files']['Sales.csv']==hashed(DIR/'Sales.csv')
    return {p.relative_to(HERE).as_posix():hashed(p) for p in (ROOT/'Agreement.json',ROOT/'Prices.json',
         DIR/'Agreement.json',DIR/'Choices.json',HERE2/'Plan.md',HERE2/'fixed.py', HERE2/'day.py',HERE2/'simulate.py',HERE2/'boundaries.py')}
def nominations():
    choices={}
    for a in rows(DIR/'Choices.csv'):
        pair=(a['period'],v.epoch(a['decision_utc']))
        assert pair not in choices and a['plurality']in ('',*v.TICKERS)
        choices[pair]=a['plurality']
    assert sorted(choices)==sorted((p,z)for p in ('early','later')for z in range(*PERIODS[p],6*v.H))
    return choices
def controls():
    prior={(a['period'],int(a['micro'])):a for a in rows(DIR/'Accounts.csv')if a['strategy']=='plurality'}
    lots=defaultdict(dict)
    cash=defaultdict(lambda:D(8))
    for a in rows(DIR/'Sales.csv'):
        if a['strategy']!='plurality':continue
        p=(a['period'],int(a['micro']))
        k=a['decision'],a['symbol']
        assert k not in lots[p]
        lots[p][k]=norm(a)
        cash[p]+=D(a['net'])
        assert cash[p]==D(a['settled'])
    assert len(lots)==len(prior)==12
    for k,c in prior.items():
        assert cash[k]==D(c['cash']) and len(lots[k])==int(c['sales'])
        assert not int(c['missing']) and not int(c['unresolved'])
    return prior,lots
def library(choices):
    source={}
    placed=Counter()
    wanted={(p,m,v.iso(d),s)for (p,d),s in choices.items()if s for m in MICS if d+25*v.H<PERIODS[p][1]}
    def add(k,info,name):
        if k in source:
            assert source[k][:2]==info
            placed['shared']+=1
        else:
            source[k]=(*info,name)
            placed[name]+=1
    for r in rows(ROOT/'Opportunities.csv'):
        k=r['venue'],int(r['micro']),r['decision'],r['symbol']
        if k in wanted:add(k,(r['status'],norm(r) if r['status']=='ok'else None),'timing')
    for path in ('support/Sales.csv','Sales.csv','support/Limited-sales.csv','affordable/Sales.csv','transfer/Sales.csv'):
        for r in rows(HERE/path):
            if path=='Sales.csv':r['period']={'all':'later','recent':'recent'}[r['span']]
            if path=='transfer/Sales.csv':
                if r['period']!='early':continue
                r.update(units=r['quantity'],sell=r['sale'],settled=r['closed'])
            k=key(r)
            if k not in wanted:continue
            if v.terms(D(r['settled'])-D(r['net']))==TICKET:add(k,('ok',norm(r)),path)
    for k,(status,rec,_)in source.items():
        if status=='ok':integrity(rec,k[2],k[1])
        else:assert status in ('open','close') and rec is None
    return source,dict(placed),wanted
def setup():
    pins=frozen()
    choices=nominations()
    prior,lots=controls()
    cache,counts,wanted=library(choices)
    for (p,m),account in lots.items():
        for (stamp,s),r in account.items():
            k=archive(p),m,stamp,s
            assert k in wanted and choices[archive(p),v.epoch(stamp)]==s
            if k in cache:assert cache[k][:2]==('ok',r)
    raw=dict(frozen=pins,decisions=len(choices),nominated=sum(bool(x)for x in choices.values()),scheduled_keys=len(wanted),
       available=len(cache),sources=counts,accounts=len(prior),sales=sum(map(len,lots.values())))
    return raw,choices,prior,lots,cache
if __name__=='__main__':
    op,=sys.argv[1:]
    assert op in ('seal','verify')
    result=setup()[0]
    print(keep(HERE2/'Inputs.json',pack(result),op=='seal'),{k:n for k,n in result.items() if k!='frozen'})
