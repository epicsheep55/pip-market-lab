"""Independent reserve logic. This code does not import the leader's revision."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from benchmark import *
from rotation import fixture,designed
from copy import deepcopy

def index(out):
    groups=[r['group'] for r in out['shortlist']]
    if not groups:return -1
    if groups.count(groups[0])==1:return -2
    return groups.index(groups[0],1)
def ref(c,first=None):
    base=choose(c) if first is None else first
    slot=index(base)
    if slot==-1:return base,'empty'
    if slot==-2:return base,'single'
    prior=set(c.last or {})
    victim=base['shortlist'][slot]
    if victim['asset'] not in prior:return base,'fresh'
    prior.update(p['asset']for p in base['shortlist'])
    if len(prior)>100000:return base,'limit'
    second=choose(replace(c,last=dict.fromkeys(prior,c.now)))
    possible=[p for p in second['shortlist'] if p['group']==victim['group'] and p['venue']==victim['venue']]
    if not possible:return base,'unavailable'
    revised=deepcopy(base)
    revised['shortlist'][slot]=possible[0]
    return revised,'replaced'

def set_case(label,n=3,step=0,slots=2,group_count=1,remember=True):
    now=T+60*step
    cat={}
    rows=[]
    fees={}
    for i in range(group_count):
        v='V'+str(i)
        fees[v]=(slots,0,False)
        for j in range(n):
            p=f'p{j:04d}'
            rows.append((v,p,now,1999,2000,P,P,VOL+n-j))
            cat[v,p]=(f'g{i}a{j}',f'g{i}','USDT',1,True)
    return Case(label,tuple(rows),cat,fees,now=now,capacity=2,last={'g0a1':T-300} if remember else {},turn=step)
def extras():
    c=set_case('base')
    a,b,d=c.rows
    yield ('replaced',replace(c,tag='boundary 300'))
    yield ('empty',replace(c,tag='nothing',rows=()))
    yield ('single',replace(c,tag='one only',capacity=1))
    yield ('fresh',replace(c,tag='second unseen',last={}))
    yield ('fresh',replace(c,tag='second cooling',last={'g0a1':T-299}))
    yield ('fresh',replace(c,tag='second future',last={'g0a1':T+1}))
    yield ('unavailable',replace(c,tag='none left',rows=(a,b,)))
    yield ('unavailable',replace(c,tag='already seen',last={'g0a1':T-301,'g0a2':T-300}))
    for value in (0,1):
        alt=patch(d,0,'ALT')
        cat={**c.catalog,('ALT',alt[1]):c.catalog['V0',d[1]]}
        yield ('unavailable',replace(c,tag=f'wrong venue, deny {value}',rows=(a,b,alt),catalog=cat,providers={**c.providers,'ALT':(2,0,bool(value))}))
    yield ('single',replace(c,tag='other group',rows=(a,b,d),catalog={**c.catalog,('V0',d[1]):('g0a2','g2','USDC',1,True)},capacity=3))
    second_other=replace(c,tag='other group only',rows=(a,b,d,patch(d,1,'extra')),
                         providers={'V0':(3,0,False)},capacity=3,
                         catalog={**c.catalog,('V0',d[1]):('g0a2','g2','USDC',1,True),
                                  ('V0','extra'):('g0a3','g2','USDC',1,True)})
    yield ('unavailable',second_other)
    yield ('unavailable',replace(c,tag='conflicted',rows=(a,b,d,patch(d,7,VOL))))
    yield ('unavailable',replace(c,tag='alternate same canonical',catalog={**c.catalog,('V0',d[1]):('g0a0','g0','USDT',P,True)}))
    for i,val in ((2,T+1),(2,T-61),(3,True),(3,11),(4,0),(5,P-1),(6,P-1),(7,VOL-1)):
        yield ('unavailable',replace(c,tag=f'bad unused {i} {val}',rows=(a,b,patch(d,i,val))))
    fresh=set_case('all incumbents excluded',n=5,slots=4)
    yield ('replaced',replace(fresh,capacity=4))
    c5=set_case('alternate behind quota',n=5,slots=2)
    a,b,d,e,f=c5.rows
    # In rank order the first two are left, next two right and last left.
    rows=(a,b,patch(d,0,'V1'),patch(e,0,'V1'),f)
    cat={(r[0],r[1]):c5.catalog['V0',r[1]]for r in rows}
    hold=replace(c5,rows=rows,catalog=cat,providers={**c5.providers,'V1':(2,0,False)})
    yield ('unavailable',hold)
    yield ('replaced',replace(hold,tag='alternate when rival feed closed',providers={**hold.providers,'V1':(0,0,True)}))
    alias=patch(d,0,'V1')
    yield ('replaced',replace(c,tag='same display different official asset',rows=(a,b,d,alias),
                             providers={**c.providers,'V1':(1,0,False)},catalog={**c.catalog,('V1',d[1]):('g0a3','g0','USDT',1,True)}))
    for n in (99999,100000):
        prior={**c.last,**{f'q{i}':T-500 for i in range(n-1)}}
        yield ('limit'if n==100000 else 'replaced',replace(c,tag=f'memory {n}',last=prior))
def longitudinal():
    original=__import__('json').loads((here/'Rotation-01.json').read_bytes())['records']
    spec=designed()
    for name in ('unseen','forgotten','singleton'):
        past={}
        log=[]
        for t in range(60):
            if name=='singleton':
                c=replace(set_case(name+str(t),n=50,step=t,slots=1,group_count=12),last=past.copy(),capacity=12)
            else:c=fixture(spec,t,{} if name=='forgotten'else past)
            first=choose(c)
            out,stage=ref(c,first)
            winners=sorted(p['asset']for p in out['shortlist'])
            assert len(winners)==len(set(winners))==12
            if name!='singleton':
                assert winners==original[name]['trace'][t]['picks']
            else:assert stage=='single'
            past.update({k:c.now for k in winners})
            log.append(dict(winners=winners,stage=stage,reviewed=len(past)))
            yield name,t,c,first,(out,stage),len(past)
        assert {'unseen':115,'forgotten':12,'singleton':60}[name]==len(past)
def team_sets():
    for n in WIDTHS:
        for s in CASES:
            d=snapshot(n,s)
            for t in (0,7):
                c=decode(d,f'{n}-{s}-{t}',t)
                first=choose(c)
                i=index(first)
                if i>=0:
                    last={**c.last,first['shortlist'][i]['asset']:c.now-300}
                    c=replace(c,last=last)
                    assert choose(c)==first
                yield c,first,ref(c,first)
def forecast():
    predictions={}
    for stage,c in extras():
        first=choose(c)
        y=ref(c,first)
        assert y[1]==stage,(stage,c.tag,y)
        predictions[c.tag]=stamp(binary(y))
    return predictions
def prep():
    files=('reserve_check.py','reserve_checked.py','ReservePlan.md','Preflight.json','audit.py','benchmark.py','Rotation-01.json',
           'rotation.py','../Plan.md','../Novelty.md','../screen.py','../invented.py')
    hashes=pins(*files)
    sealed()
    assert hashes['Rotation-01.json']=='aac76465542984bd2f0e790a08da3052ba54d79648e55967f08d7aa5accdd445'
    pred=forecast()
    assert hashes==pins(*files)
    print('Preflight',save(here/'ReserveSeal.json',dict(sources=hashes,predictions=pred)),len(pred),'additional checks')
if __name__=='__main__':
    assert __debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)
    prep()

