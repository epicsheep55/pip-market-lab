"""Run a closed prefix without collecting data, skipping all prior development outcomes."""
import sys,os,json,hashlib,time
from pathlib import Path
import repeat_math as m
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'comparison'))
import compare as c
SOURCES=['Repeats.md','Sampling.md','repeat_math.py','repeats.py','test_repeats.py']
PLAN='8f90a1e70fda5fbfffa0de7a9123f3e62ea40ea1a08fd6bc30774c209f88b185'
LOCK=HERE/'sealed.json'
D=HERE/'outcomes'
def seal_values():
    m.check(sys.version_info[:2]==(3,12))
    m.check(tuple(c.TEAMS)==('majors','networks','scaling','defi','ai','infrastructure','gaming','payments','memes'))
    m.check(c.dig((HERE/'Repeats.md').read_bytes())==PLAN)
    return dict(files={k:c.dig((HERE/k).read_bytes())for k in SOURCES},parent=c.safety())
def freeze():
    s=seal_values();s.update(locked=time.time(),history=c.at(6),start=c.at(8))
    m.check(s['locked']<s['history']-35)
    c.write(LOCK,c.dump(s))
    print(c.stamp(s['locked']),c.dig(LOCK.read_bytes()))
def verify():
    d=c.uns(LOCK.read_bytes());m.check(LOCK.resolve()==LOCK and d['locked']<c.at(6)-35)
    for k,v in seal_values().items():m.check(d[k]==v)
    return c.dig(LOCK.read_bytes())
def material(n):
    m.check(type(n)is int and 9<=n<=60 and time.time()>c.at(n-1)+1100)
    source=c.safety();receipts=[];history=[];issues=[]
    for i in range(6,n):
        head,tail=(c.read(i,k,source)for k in c.TYPES)
        receipts.append([c.dig(c.file(i,k).read_bytes())for k in c.TYPES])
        leaders={};seen=set()
        for team in c.TEAMS:
            pool,fault=c.candidates(head,team,c.at(i))
            err=sorted(set(fault)-{'age','pending','veto'})
            if err:
                issues.append(dict(start=i+1,team=team,errors=err));continue
            ranked=[x for arm,x,_ in c.choices(i,team,pool)if arm=='cash']
            m.check(len(ranked)<=1)
            if not ranked:leaders[team]=None;continue
            r=ranked[0]
            if r['base'] in seen:
                issues.append(dict(start=i+1,team=team,errors=['duplicate_leader']))
                continue
            seen.add(r['base'])
            later,_=c.candidates(tail,team,c.at(i),True)
            price=later.get(r['symbol'])
            pick={k:r[k] for k in ('base','quote','yes','ask')}
            pick.update(later_bid=price['bid'] if price is not None else None)
            leaders[team]=pick
        history.append([i+1,leaders])
    return history,issues,receipts
def result(n):
    code=verify()
    hist,faults,source=material(n)
    groups=m.tag(hist,list(c.TEAMS))
    model=m.evaluate(groups)
    return dict(last=n,code=code,sources=source,history=hist,issues=faults,
                teams=list(c.TEAMS),outcomes=groups,analysis=model)
def save(n):
    z=result(n)
    m.check(D.resolve()==D)
    D.mkdir(exist_ok=True)
    for p in sorted(D.glob('repeats-*.json')):
        old=c.uns(p.read_bytes())
        if old['last']>=n:continue
        for k in ('sources','history','outcomes'):
            m.check(z[k][:len(old[k])]==old[k])
    path=D/f'repeats-{n:02d}.json';raw=c.dump(z)
    m.check(path.resolve()==path)
    if path.exists():m.check(path.read_bytes()==raw)
    else:c.write(path,raw)
    print('verified',n,c.dig(raw))
    print({k:v for k,v in z['analysis']['total'].items()if k!='omit_base'})
    print(z['analysis']['random'])
if __name__=='__main__':
    if sys.argv[1]=='freeze':freeze()
    else:save(int(sys.argv[1]))
