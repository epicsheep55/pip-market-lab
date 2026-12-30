"""One-decision shadow. Inputs deliberately projected to public offers and the observed baseline at selection."""
from collections import Counter,defaultdict
from typing import NamedTuple
from pathlib import Path
from hashlib import sha256,file_digest
import gzip,json

D=Path(__file__).resolve().parent
BASE=D.parent/'architecture'/'priority'
SOURCES={'worlds.ndjson.gz':'3c9a9c315093d57361689725af3b2d2404f967413f7015fd2acb503d3c687c4f',
         'matched.ndjson.gz':'61e1b603c0b964de6e1ad70e58a55d8035edbd483beba44d213e028b132bc794'}

def check(ok,why):
    if not ok:raise ValueError(why)

class Offer(NamedTuple):
    i:int
    venue:str
    direct:bool
    issuer:int
    program:int
    revision:int
    age:int
    apparent_risk:bool
    rejected:bool

    def blocked(self,flags):
        return self.venue!='pumpswap' or self.i in flags or self.apparent_risk or self.rejected

    def hint(self,flags):
        return not self.blocked(flags) and 0<=self.age<=90

class Inputs(NamedTuple):
    world:int
    cycle:int
    offers:dict
    before:tuple
    after:tuple
    available:tuple
    flags:frozenset
    retry:int|None

def project(tape,baseline):
    keyed={o['i']:Offer(*(o[k] for k in Offer._fields)) for o in tape['offers']}
    return Inputs(tape['world'],tape['cycle'],keyed,tuple(baseline['before']),
        tuple(baseline['after']),tuple(baseline['available']),frozenset(baseline['warnings']),tape['retry'])

def venues(s,p):
    return {s.offers[i].venue for i in p}

def select(s):
    x=s.after
    if x!=s.before:return x,'prior_rotation'
    targets=[i for i in reversed(x)if i!=s.retry and s.offers[i].blocked(s.flags)]
    if not targets:return x,'no_target'
    alternatives=[i for i in s.available if i not in x and i!=s.retry and s.offers[i].hint(s.flags)]
    if not alternatives:return x,'no_reserve'
    breadth=len(venues(s,x))
    for i in alternatives:
        for j in targets:
            trial=tuple(i if k==j else k for k in x)
            if len(venues(s,trial))>=breadth:return trial,'shadow'
    return x,'would_reduce_breadth'

def verify(s,new,reason):
    old=s.after
    check(1<=len(old)==len(new)==len(set(new))<=3,'capacity')
    check((s.retry in old)==(s.retry in new),'protected retry')
    check(len(venues(s,new))>=len(venues(s,old)),'venue loss')
    old_h={i for i in old if s.offers[i].hint(s.flags)}
    new_h={i for i in new if s.offers[i].hint(s.flags)}
    check(old_h<=new_h and len(new_h-old_h)==int(reason=='shadow'),'hint loss')
    check(sum(i!=j for i,j in zip(new,s.before,strict=True))<=1,'more than one change')
    if new!=old:
        check(not (set(new)-set(s.available)),'outside reserve')
    return old_h,new_h

def study():
    tallies=defaultdict(Counter)
    buckets=defaultdict(set)
    choices=[]
    for name,digest in SOURCES.items():
        with (BASE/name).open('rb')as f:check(file_digest(f,'sha256').hexdigest()==digest,'source drift')
    with gzip.open(BASE/'worlds.ndjson.gz')as ins,gzip.open(BASE/'matched.ndjson.gz')as actual:
        for i,(raw,obs)in enumerate(zip(ins,actual,strict=True)):
            b=json.loads(obs)
            check((b['world'],b['cycle'])==(i//120,i%120+1),'actual order')
            base=b['base']
            del b
            s=project(json.loads(raw),base)
            check((s.world,s.cycle)==(i//120,i%120+1),'input order')
            new,reason=select(s)
            old=s.after
            before,after=verify(s,new,reason)
            check([int(j in before)for j in old]==base['hints'],('differing prescreen',i))
            ia={s.offers[x].issuer for x in old}
            ib={s.offers[x].issuer for x in new}
            for block in ('all','half'+str((s.cycle-1)//60+1),f'world{s.world:02d}'):
                counter=tallies[block]
                counter[reason]+=1
                counter.update(dict(cycles=1,attempts=len(old),vacant=3-len(old),base=len(before),hint=len(after),
                    base_venues=len(venues(s,old)),shadow_venues=len(venues(s,new)),
                    base_issuers=len(ia),shadow_issuers=len(ib),fewer_issuers=int(len(ib)<len(ia)),
                    lost_issuer_occurrences=len(ia-ib),added_issuer_occurrences=len(ib-ia)))
            for label,ids in [('base',old),('shadow',new),('base_hint',before),('shadow_hint',after)]:
                for j in ids:
                    a=s.offers[j]
                    buckets[label+'_keys'].add((s.world,)+tuple(a[:6]))
                    buckets[label+'_issuer'].add((s.world,a.issuer))
                    buckets[label+'_mints'].add((s.world,j))
            if old!=new:choices.append([s.world,s.cycle,old,new,len(ia),len(ib)])
    t=tallies['all']
    check((t['cycles'],t['base'],t['attempts'])==(2880,4049,8635),'rows')
    stats={k:len(v) for k,v in sorted(buckets.items())}
    for k in ('keys','mints','issuer'):
        stats['lost_'+k]=len(buckets['base_'+k]-buckets['shadow_'+k])
        stats['gained_'+k]=len(buckets['shadow_'+k]-buckets['base_'+k])
    return {'mode':'One baseline snapshot per decision, no feedback, no counterfactual responses. Every alternate outcome unknown.',
        'inputs':SOURCES,'tallies':tallies,'history':stats,'possible_strict_successes_on_alternates_only':[0,len(choices)],
        'changes_columns':['world','cycle','actual','shadow','actual_issuer_count','shadow_issuer_count'],
        'changes':choices}

def test():
    def example(i,venue='pumpswap',age=0,bad=False):
        return Offer(i,venue,True,i,0,0,age,False,bad)
    a={0:example(0,'raydium'),1:example(1,'raydium'),2:example(2),3:example(3,age=90),4:example(4,age=91)}
    def case(x=(0,1,2),first=None,flags=(),retry=None,available=(0,1,2,4,3)):
        s=Inputs(0,1,a,first or x,x,available,frozenset(flags),retry)
        y,k=select(s)
        verify(s,y,k)
        return y,k
    check(case()[0]==(0,3,2),'reverse target')
    check(case(retry=1)[0]==(3,1,2),'protected')
    check(case(retry=3)[1]=='no_reserve','reserved incoming')
    check(case(x=(0,2))[1]=='would_reduce_breadth','breadth')
    check(case(x=(0,))[0]==(2,),'vacancy without adding a seat')
    check(case(flags=[3])[1]=='no_reserve','warning')
    check(case(available=(0,1,2,4))[1]=='no_reserve','deferred')
    check(case(first=(0,4,2))[1]=='prior_rotation','prior')
    check(case(x=(2,4))[1]=='no_target','age only')
if __name__=='__main__':
    test()
    report=study()
    out=D/'shadow-tickets.json'
    data=(json.dumps(report,sort_keys=True,separators=(',',':'))+'\n').encode()
    if out.exists():check(out.read_bytes()==data,'output drift')
    else:
        with out.open('xb')as f:f.write(data)
    print(sha256(data).hexdigest(),report['tallies']['all'])
    print(report['history'])
