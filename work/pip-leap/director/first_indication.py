"""Pre-response informational ranking. No candidate or inspection is changed."""
from shadow_tickets import BASE,SOURCES,check,project,gzip,json,file_digest,sha256,Counter,defaultdict
from pathlib import Path
from fractions import Fraction as F

def choose(x):
    hints=[i for i in x.after if x.offers[i].hint(x.flags)]
    return tuple(hints),min(hints,key=lambda i:x.offers[i].age,default=None)

def source():
    for name,h in SOURCES.items():
        with (BASE/name).open('rb')as stream:
            check(file_digest(stream,'sha256').hexdigest()==h,'inputs drifted')
    with gzip.open(BASE/'worlds.ndjson.gz')as tape,gzip.open(BASE/'matched.ndjson.gz')as actual:
        for idx,(external,observed)in enumerate(zip(tape,actual,strict=True)):
            baseline=json.loads(observed)['base']
            frame=project(json.loads(external),baseline)
            check((frame.world,frame.cycle)==(idx//120,idx%120+1),'clock')
            pool,young=choose(frame)
            # Only now use the recorded completion fields for scoring.
            slots={a['i']:a for a in baseline['slots']}
            check(tuple(i for i,p in slots.items() if p['hint'])==pool,'indications')
            check(all(i in pool for i,p in slots.items()if p['strict']),'strict subset')
            yield frame,slots,pool,young

def tally():
    groups=defaultdict(Counter)
    sets=defaultdict(set)
    for x,slots,pool,young in source():
        n=len(pool)
        last=max(a['lag']for a in slots.values())
        first=pool[0]if pool else None
        facts=Counter(slates=1)
        facts[f'width_{n}']+=1
        if n:
            facts['changed']=int(first!=young)
            for name,i in (('first',first),('fresh',young)):
                receipt=slots[i]
                offer=x.offers[i]
                for field in ('received','current','eligible','supported','strict'):
                    facts[name+'_'+field]=int(receipt[field])
                facts[name+'_age_sum']=offer.age
                facts[name+'_would_be_late']=int(receipt['age']>90)
                facts[name+'_strict_within_end_age']=int(receipt['strict'] and offer.age+last<=90)
            total=sum(int(slots[i]['strict'])for i in pool)
            facts['strict_any']=int(total>0)
            facts['uniform_strict']=F(total,n)
            delta=facts['fresh_strict']-facts['first_strict']
            facts['delta']=delta
            facts['fresh_minus_uniform']=facts['fresh_strict']-facts['uniform_strict']
            facts[['tie','win','loss'][delta]]=1
        modes=['all']
        if n:modes.append('nonempty')
        if n>=2:modes.append('multi')
        if first!=young:modes.append('different')
        for key in modes:
            for segment in ('overall','h'+str(1+int(x.cycle>60)),f'w{x.world:02d}'):
                root=key+'_'+segment
                groups[root].update(facts)
                if n:
                    for label,i in (('first',first),('fresh',young)):
                        sets[root+'_'+label].add((x.world,x.offers[i].issuer))
    for k,t in groups.items():
        t['first_issuers']=len(sets[k+'_first'])
        t['fresh_issuers']=len(sets[k+'_fresh'])
        check(t['delta']==t['fresh_strict']-t['first_strict']==t['win']-t['loss'],'delta')
    check(groups['all_overall']['slates']==2880,'coverage')
    multis=groups['multi_overall']
    world_delta={k:v['delta']for k,v in groups.items()if k.startswith('multi_w')}
    check(sum(world_delta.values())==multis['delta'],'world accounting')
    gates={'halves':all(groups['multi_h'+str(i)]['delta']>=0 for i in (1,2)),
      'worlds':len(world_delta)==24 and min(world_delta.values())>=0,
      'control':multis['fresh_minus_uniform']>=0,
      'issuers':multis['fresh_issuers']>=multis['first_issuers']}
    return dict(caveat='Synthetic display priority only. Same inspections and total outcomes. Age-only at last response cannot certify continuing evidence.',
       gates=gates,summary=groups,world_delta=world_delta)

def tests():
    from shadow_tickets import Offer,Inputs
    def sample(ages,flags=()):
        offers={i:Offer(i,'pumpswap',True,i,0,0,v,False,False)for i,v in enumerate(ages)}
        observed=tuple(offers)
        return choose(Inputs(1,1,offers,observed,observed,observed,frozenset(flags),None))
    check(sample([90,4,4])==((0,1,2),1),'stable tie')
    check(sample([-1,91,90])==((2,),2),'boundary')
    check(sample([1,2,3],[0,1,2])==((),None),'empty slate')
    check(sample([9,10])==((0,1),0),'vacancy')
if __name__=='__main__':
    tests()
    out=tally()
    data=(json.dumps(out,sort_keys=True,default=str,indent=2)+'\n').encode()
    dest=Path(__file__).with_name('first-indication.json')
    if dest.exists():check(dest.read_bytes()==data,'drift')
    else:
        with dest.open('xb')as f:f.write(data)
    print(sha256(data).hexdigest(),out['gates'])
    print(out['summary']['multi_overall'])
    print(out['world_delta'])
    for name in ['all_overall','multi_h1','multi_h2','different_overall']:
        t=out['summary'][name]
        print(name,t['slates'],t['first_strict'],t['fresh_strict'],t['uniform_strict'])
