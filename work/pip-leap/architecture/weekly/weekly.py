"""A separate low-memory validation of the fixed weekly design. Offline only."""
from pathlib import Path
from datetime import datetime,timezone,timedelta
from collections import defaultdict,Counter
from fractions import Fraction as Q
from datetime import date
from statistics import mean
from itertools import combinations
from math import comb,prod
import hashlib,zipfile,json,sys
HERE=Path(__file__).resolve().parent
D=HERE.parents[1]/'director'
FILE='7f3c6a94fac54e8e33c4355a726708e8255200422bcc0787d47e0bc3c522a423'
DESIGN='28c4ae4feeef9f47c58a5ed0b05345bf13b6dacdd467ffe545532d7c62d762bd'
SYMBOLS={'mixed':['BNB','BTC','ETH','TAO','XRP','ZEC'],'ecosystem':['BONK','JUP','ORCA','PYTH','RAY','WIF']}
T=723662
COSTS={'raw':(Q(1),0),'single':(Q(499,500),0),'primary':(Q(499,500)**2,6129),'stress':(Q(199,200)**2,6129)}
def check(b,what='invalid weekly observation'):
    if not b:raise ValueError(what)
def digest(p):
    check(p.resolve()==p)
    with p.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def source(home=D):
    path=home/'weekly-observations.json'
    check(digest(path)==FILE and digest(home/'Weekly-design.md')==DESIGN)
    raw=json.loads(path.read_bytes())
    check(raw['design']==DESIGN)
    check(len(raw['dates'])==78 and len(raw['sources'])==216)
    return raw
def recheck(obs):
    """Independent path from exact date to physical line address in each archive."""
    counts=Counter();bad=set()
    for group,assets in SYMBOLS.items():
        d=obs['raw'][group];check(sorted(d)==assets)
        step=5 if group=='ecosystem'else 60
        root=HERE.parents[2]/'pip-eight-evidence'
        for symbol in assets:
            todo=defaultdict(dict)
            p=root/'sibling-archive' if step==5 else root/'macro-archive' if symbol=='BTC' else HERE.parent/'archive'
            check(len(d[symbol])==78)
            for i,entry in enumerate(d[symbol]):
                dt=datetime(2025,2,1,tzinfo=timezone.utc)+timedelta(weeks=i)
                check(dt.isoformat()==obs['dates'][i])
                fields=['open1'] if i==77 else ['open0']if i==0 else ['before','open1'] if i==76 else ['before','open0','open1']
                check(sorted(entry)==sorted(fields))
                for key in fields:
                    when=dt+timedelta(minutes={'before':-step,'open0':0,'open1':60}[key])
                    suffix='5m'if step==5 else '1h'
                    name=f'{symbol}USDT-{suffix}-{when:%Y-%m}.zip'
                    line=((when.day-1)*1440+when.hour*60+when.minute)//step
                    check(line not in todo[name]);todo[name][line]=i,key,int(when.timestamp())*10**6
            check(len(todo)==18)
            for name,needed in todo.items():
                f=p/name
                z=obs['sources'][name]
                check(digest(f)==z['sha256'] and len(needed)==z['boundaries'])
                counts['sources']+=1
                with zipfile.ZipFile(f) as archive:
                    check(archive.namelist()==[name[:-4]+'.csv'])
                    with archive.open(archive.namelist()[0]) as h:
                        for j,line in enumerate(h):
                            if j not in needed:continue
                            i,key,ts=needed[j]
                            v=line.decode('ascii').rstrip().split(',')
                            check(int(v[0])==ts and int(v[6])+1==ts+step*60*10**6)
                            o,H,l,C=map(Q,v[1:5])
                            value=v[4 if key=='before' else 1] if int(v[8])>0 and 0<l<=o<=H and l<=C<=H else None
                            check(value==d[symbol][i][key])
                            if value is None:bad.add((symbol,i,key))
                            counts['checks']+=1
                        check(j+1==z['rows'])
                        counts['lines']+=j+1
    check(counts['sources']==216 and counts['checks']==2748 and bad==set(map(tuple,obs['invalid'])))
    return dict(counts,missing=len(bad))

def proceeds(start,end,scenario):
    factor,fixed=COSTS[scenario]
    q=Q(end)/Q(start)
    return (T*q*factor).__floor__()-T-fixed

def winners(panel):
    names=sorted(panel);rows=[]
    check(len(names)==6 and all(len(panel[x])==78 for x in names))
    indexed={}
    for i in range(1,77):
        prior={k:panel[k][i-1]['open0'] for k in names}
        latest={k:panel[k][i]['before'] for k in names}
        if any(j is None for j in [*prior.values(),*latest.values()]):
            indexed[i]=None
            continue
        ranks={k:Q(latest[k])/Q(prior[k]) for k in names}
        indexed[i]=tuple(min(group,key=lambda sym:(-ranks[sym],sym)) for group in (names[:3],names[3:]))
    for i in range(3,77):
        r=dict(index=i,half=1 if i<=39 else 2)
        damaged=[j for j in range(i-2,i+1)if indexed[j] is None]
        if damaged:
            rows.append(r|dict(state='incomplete_ranking',gaps=damaged));continue
        pair=indexed[i]
        enters=[panel[k][i]['open1'] for k in pair]
        leaves=[panel[k][i+1]['open1'] for k in pair]
        if None in enters+leaves:
            rows.append(r|dict(state='missing_price',pair=pair));continue
        earlier=[j for j in [i-1,i-2]]
        rep=tuple(any(sym in indexed[j] for j in earlier) for sym in pair)
        payouts={s:tuple(proceeds(a,b,s)for a,b in zip(enters,leaves))for s in COSTS}
        rows.append(r|dict(state='complete',pair=pair,entries=enters,ends=leaves,skips=rep,profits=payouts))
    return rows

def conditional(recs,model,key,total):
    """If the A and B leaders differ in recent status, compare all permissible assignments."""
    blocks=defaultdict(list)
    for v in recs:
        if sum(v['skips'])!=1:continue
        a,b=v['profits'][model]
        blocks[key(v)].append((int(v['skips'][0]),a-b))
    design=[];residual=Q(0);noise=Q(0);mass=1;overlap=0
    for label,sample in sorted(blocks.items()):
        n=len(sample)
        k=sum(x for x,y in sample)
        center=Q(sum(y for x,y in sample),n)
        mask=sum(y for x,y in sample if x)
        actual=Q(k*center-mask,2*total)
        variance=Q(0)
        if 0<k<n:
            overlap+=n
            dispersion=sum((x-center)**2 for _,x in sample)/n
            variance=dispersion*k*(n-k)/(n-1)/(4*total**2)
        qty=comb(n,k);mass*=qty
        if qty<=7000:
            effects=[Q(k*center-sum(z),2*total)for z in combinations((y for _,y in sample),k)]
            check(len(effects)==qty and sum(effects)==0 and mean(x*x for x in effects)==variance and actual in effects)
        design.append(dict(stratum=label,starts=n,skipped_first=k,possible=qty,residual=float(actual),variance=float(variance)))
        residual+=actual;noise+=variance
    return dict(starts=sum(b['starts']for b in design),overlap=overlap,possibilities=mass,
                residual=float(residual) if total else None,variance=float(noise) if total else None,strata=design)

def evaluate(group,model):
    records=[v for v in group if v['state']=='complete']
    n=len(records)
    base=[];left=[];effect=[];expected=[];muting=defaultdict(Q);choices=1
    for rec in records:
        x=rec['profits'][model]
        skips=rec['skips']
        base.append(Q(sum(x),2))
        kept=Q(sum(y for y,s in zip(x,skips) if not s),2)
        left.append(kept);effect.append(kept-base[-1])
        expected.append(-base[-1]*sum(skips)/2)
        if sum(skips)==1:choices*=2
        for name,y,skip in zip(rec['pair'],x,skips):
            if skip:muting[name]-=Q(y,2)
    check(sum(effect)==sum(muting.values()))
    plain=mean(effect)-mean(expected) if n else None
    best=max(range(n),key=effect.__getitem__,default=None)
    avg=lambda a:float(mean(a)) if a else None
    controls={}
    for label,fn in [('counts',lambda z:'all'),('pair',lambda z:'/'.join(z['pair'])),
                     ('block',lambda z:'/'.join(z['pair'])+'/H'+str(z['half']))]:
        ctrl=conditional(records,model,fn,n)
        ctrl['composition']=float(plain)-ctrl['residual'] if n else None
        controls[label]=ctrl
    return dict(planned=len(group),n=n,skips=sum(sum(x['skips']) for x in records),base=avg(base),remaining=avg(left),
                effect=avg(effect),expected=avg(expected),excess=float(plain) if n else None,random_choices=choices,
                omit={k:float((sum(effect)-v)/n)for k,v in sorted(muting.items())},
                best=records[best]['index'] if best is not None else None,
                removing_best=avg([p for j,p in enumerate(effect)if j!=best]),controls=controls)

def form(panel):
    events=winners(panel);labels=Counter(u['state']for u in events)
    spans=[e['index']for e in events if e['state']=='complete']
    out=dict(states=dict(labels),events=events,models={},hold={})
    for model in COSTS:
        out['models'][model]=dict(all=evaluate(events,model),
            first=evaluate([e for e in events if e['half']==1],model),
            second=evaluate([e for e in events if e['half']==2],model))
        if spans:
            by_coin={k:(proceeds(p[min(spans)]['open1'],p[max(spans)+1]['open1'],model)
                  if p[min(spans)]['open1']and p[max(spans)+1]['open1'] else None)for k,p in panel.items()}
            out['hold'][model]=dict(by_coin=by_coin,mean=float(mean(by_coin.values())) if None not in by_coin.values()else None,
                  first=min(spans),end=max(spans)+1)
    return out

def generate(full=False):
    obs=source()
    validation=recheck(obs)if full else None
    panels={k:form(obs['raw'][k])for k in SYMBOLS}
    x=dict(archive=FILE,design=DESIGN,validation=validation,panels=panels,dates=obs['dates'],code=digest(Path(__file__).resolve()))
    raw=(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
    if full:
        p=HERE/'weekly.json'
        check(p.resolve()==p)
        if p.exists():check(p.read_bytes()==raw)
        else:
            with p.open('xb')as f:f.write(raw)
    print(hashlib.sha256(raw).hexdigest(),validation)
    for k,v in panels.items():
        a=v['models']['primary']['all']
        print(k,v['states'],[(f,round(a[f],3))for f in ['base','remaining','effect','expected','excess']])
        print({t:(b['overlap'],b['starts'],b['residual']) for t,b in a['controls'].items()})
if __name__=='__main__':generate(sys.argv[1:] == ['full'])
