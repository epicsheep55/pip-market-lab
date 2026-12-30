"""Synthetic one-step queue comparison. Never call an exchange or evaluate a wallet."""
import itertools,sys,json,hashlib,runpy,math
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'offline'))
from tests.test_repeat_preference import weak,market,NOW,replace,pool
from agents.strength import warning
from data import feeds
from data.migration import canonical_pump_address
from agents.proof import migration_problem
from agents.common import fresh
from live.tokens import USDC,WSOL
KNOWN='4ace39bffef0a2b01b94e6648cb7c6b198073fcad8f16adc24bad242e5ed161a'
SRC=ROOT.parents[2]/'pip-marks/data/feeds.py'
def need(x):
    if not x:raise ValueError('invariant')
need(hashlib.sha256(SRC.read_bytes()).hexdigest()==KNOWN)
old=runpy.run_path(str(SRC))
def legacy(chosen,full,warnings,reviewed,history,rechecks,cycle,now):
    x=old['rotate_weak_lead'](chosen,full,history,reviewed,rechecks,cycle,now)
    if x is chosen:
        x=old['rotate_warned_lead'](chosen,full,warnings,reviewed,history,rechecks,
             cycle,now,migration_only=True,sol_price=61.29)
    return x
def opportunity(c,w,now):
    return (c.dex_id=='pumpswap' and canonical_pump_address(c)is True
            and 0<=now-c.observed_at<=90 and c.mint not in w and not warning(c)
            and(c.migration_verified is None or not migration_problem(c,now)))
def count(v,w):return sum(opportunity(c,w,NOW)for c in v)
def compare(detail):
    w,h=weak()
    alt=market(2301)
    choices={'canonical':alt,'outside':pool(2413),'aged':replace(alt,observed_at=NOW-107),
        'mismatch':replace(alt,migration_verified=True),'warning':replace(alt,dev_dumps=1),
        'bad':replace(alt,migration_verified=False),'not_directional':market(2308,buys_5m=35,sells_5m=3)}
    rs=Counter();cases=Counter();per={}
    base=pool(2201);quiet=market(2180);third=market(2203);extra=market(2307,USDC)
    for a,age,mark,protect,second,choice,move in itertools.product(
            ['weak','missing'],[None,0,1,2,9,10],['none','lead','weak','pool'],
            ['none','original','lead','both'],['none','canonical','outside'],
            choices,['early','late']):
        offered=choices[choice]
        last={w.mint:12}
        if age is not None:last[base.mint]=13-age
        flag=frozenset({'weak':[w.mint],'lead':[offered.mint],'pool':[base.mint],'none':[]}[mark])
        chosen=[w,base,third]if move=='early' else[base,third,w]
        poolset=[*chosen,offered]
        if second!='none':poolset.append(extra if second=='canonical'else pool(2919))
        retries=tuple((v.mint,v.pair)for v in {'none':[],'lead':[offered],'original':[base],'both':[base,w]}[protect])
        history=h if a=='weak'else{}
        params=(chosen,poolset,flag,last,history,retries,13,NOW)
        pre=repr(params)
        prior=legacy(*params)
        current=feeds.rotate_market_lead(*params,sol_price=61.29)
        need(pre==repr(params))
        delta=[(u,v)for u,v in zip(chosen,current,strict=True)if u is not v]
        need(len(delta)<=1 and len({v.mint for v in current})==3)
        for origin,new in delta:
            need(any(new is x for x in poolset[3:])and opportunity(new,flag,NOW))
            need((origin.mint,origin.pair) not in retries and (new.mint,new.pair)not in retries)
            need(1<=13-last[origin.mint]<10)
            need(not new.quote_full and new.migration_verified is None)
        b=count(chosen,flag);p=count(prior,flag);q=count(current,flag)
        need(q>=b)
        tag='higher'if q>p else 'lower' if q<p else 'equal'
        rs['cases']+=1;rs[tag]+=1;rs['substitutions']+=bool(delta)
        rs['legacy_lost']+=p<b
        rs['new_lost']+=q<b
        rs['different']+=prior!=current
        rs['more_distinct_venues']+=len({c.dex_id for c in current})>len({c.dex_id for c in prior})
        rs['less_distinct_venues']+=len({c.dex_id for c in current})<len({c.dex_id for c in prior})
        def slate(team):
            return [(x.mint,x.pair,x.dex_id,x.quote_mint,x.token_program)for x in team]
        def seat(team):
            return next((i for i,j in enumerate(team)if j is not chosen[i]),-1)
        detail.append(dict(factors=[a,age,mark,protect,second,choice,move],
                    raw=slate(chosen),legacy=slate(prior),candidate=slate(current),
                    hints=[b,p,q],rank=[seat(prior),seat(current)]))
        cases[a,choice,tag]+=1
    per={k:{j:{s:cases[k,j,s] for s in ['higher','lower','equal']}for j in choices}for k in ['weak','missing']}
    need(rs['cases']==2*6*4*4*3*7*2)
    print(dict(rs))
    return dict(counters=dict(rs),by=per,basis=KNOWN)
def analyze():
    detail=[]
    d=compare(detail)
    need(d==json.loads((ROOT/'stress.json').read_bytes()))
    paired=Counter();rank=Counter();total=Counter();records=[]
    def compact(sd):
        names=set(x[2] for x in sd)
        return len(names),[hashlib.sha256(json.dumps(x).encode()).hexdigest()[:18]for x in sd]
    keys={}
    for v in detail:
        b,p,q=v['hints']
        for side in ['raw','legacy','candidate']:
            a,ids=compact(v[side])
            for ix,k in zip(ids,v[side]):
                need(keys.setdefault(ix,k)==k)
            v[side]=ids
            v[side+'_venues']=a
        loss=v['candidate_venues']-v['legacy_venues']
        x,y=v['rank']
        r='neither'if x==y==-1 else 'candidate_only'if x==-1 else 'baseline_only'if y==-1 else 'same'if x==y else 'different'
        rank[r]+=1
        paired[q-p,loss]+=1
        total['difference_venues']+=loss;total['difference_hints']+=q-p
        total['both_lost']+=int(q<b and p<b)
        records.append(v)
    return dict(differences=[dict(hint=x,venue=y,n=n)for(x,y),n in sorted(paired.items())],totals=dict(total),seats=dict(rank)),records
if __name__=='__main__':
    import gzip
    summary,records=analyze()
    print(summary)
    if sys.argv[1:]==['save']:
        for name,x in [('cross.json',summary),('cases.json.gz',records)]:
            raw=(json.dumps(x,sort_keys=True,separators=(',',':'))+'\n').encode()
            if name.endswith('gz'):raw=gzip.compress(raw,mtime=0)
            q=ROOT/name
            if not q.exists():
                with q.open('xb')as f:f.write(raw)
            need(q.read_bytes()==raw)
            print(name,hashlib.sha256(raw).hexdigest(),len(raw))
