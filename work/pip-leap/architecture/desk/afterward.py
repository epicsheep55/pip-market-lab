"""All public passes, as distinct from one selected pair per category."""
from pathlib import Path
from hashlib import sha256
from fractions import Fraction
from datetime import datetime,timezone,timedelta
import sys,importlib
HERE=Path(__file__).resolve().parent
X=HERE.parent/'comparison'
def need(ok):
    if not ok:raise ValueError('unverified post-vote observation')
def localmod(name,pin):
    p=X/(name+'.py')
    need(p.resolve()==p and sha256(p.read_bytes()).hexdigest()==pin)
    mod=importlib.import_module(name)
    need(Path(mod.__file__).resolve()==p)
    return mod
def stamp(value):
    return datetime.fromtimestamp(value,timezone(timedelta(hours=2))).strftime('%d %b %H:%M:%S')
def build(evidence):
    sys.path.insert(0,str(X))
    try:
        m=localmod('sample','c11efa8b0fbb0e74157a95c98db192e327a09616b0a597f10f7ba5de699b8325')
        c=localmod('compare','65535469e5b086bba1dc8c0168b172e7e2be5acde22bf363778fc877e32ed2a9')
    finally:sys.path.pop(0)
    pin=m.safety()
    need(pin=='25ab6d9a50092c9f7d9ba5ad8c81d49f44d71463cc20d8a72f82e18b26757182')
    n=evidence['starts']
    chosen={(x['slot'],x['asset']):x for x in evidence['records']if x['comparison']=='cash'}
    need(len(chosen)==sum(x['comparison']=='cash'for x in evidence['records']))
    result={}
    ready=0
    for i in range(n):
        start=m.at(i)
        a,b=[m.read(i,t,pin)for t in m.TYPES]
        ready+=a['state']=='ready'
        for j,t in enumerate(m.TYPES):
            need(evidence['sources'][i*2+j]==m.dig(m.file(i,t).read_bytes()))
        seen=set()
        for team in m.TEAMS:
            pool,_=c.candidates(a,team,start)
            resale,_=c.candidates(b,team,start,True)
            for symbol,r in pool.items():
                if not r['passed']:continue
                need(symbol.isascii() and symbol.isalnum() and symbol not in seen and 10<=r['yes']<=12)
                seen.add(symbol)
                y=resale.get(symbol)
                before=r['pct24']
                need(m.number(before)and before>=-100)
                item=dict(slot=i,at=stamp(r['at']),team=team,yes=r['yes'],quote=r['quote'],previous=before,minimum=r['min_order'],
                     ask=r['ask'],next=None,after=None,spot=None,seconds=None,bid=None,lead=False)
                if y:
                    delta=y['at']-r['at']
                    need(900<=delta<=1200.01)
                    mult=Fraction(str(y['bid']))/Fraction(str(r['ask']))
                    item.update(next=stamp(y['at']),seconds=round(delta),spot=round(float(100*(mult-1)),10),
                          after=round(float(100*(mult*Fraction(998,1000)-1)),10),bid=y['bid'])
                lead=chosen.pop((i,symbol),None)
                if lead:
                    need(lead['yes']==item['yes']and lead['minimum']==item['minimum']and lead['ask']==item['ask']and lead['later_bid']==item['bid'])
                    need((lead['net']is None)==(item['after']is None))
                    if y:need(abs(lead['net']-item['after'])<=1e-8)
                    item['lead']=True
                result.setdefault(symbol,[]).append(item)
    need(not chosen)
    return dict(observed=ready,scheduled=n,events=result)
if __name__=='__main__':
    import json
    p=HERE.parent/'handoffs'/('public-'+sys.argv[1]+'.json')
    x=build(json.loads(p.read_bytes()))
    print(x['observed'],len(x['events']),sum(map(len,x['events'].values())),len(json.dumps(x)))
    for pair in ('TAOUSDT','BTCUSDT','SOLUSDT'):
        a=[z['after'] for z in x['events'].get(pair,[])if z['after']is not None and z['yes']==10]
        print(pair,len(a),sum(v>0 for v in a),sum(a)/len(a)if a else None)
