"""Independent follow-up with explicit complete waiting-set enumeration."""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parent))
from precision import *

def spot(first):
    if not first['shortlist']:return None
    i=index(first)
    return i if i>=0 else 0
def explore(c,first):
    i=spot(first)
    if i is None:return first,'empty'
    victim=first['shortlist'][i]
    seen=set(c.last or {})
    if victim['asset']not in seen:return first,'fresh'
    seen.update(p['asset']for p in first['shortlist'])
    if len(seen)>100000:return first,'limit'
    # Enumerate a ranking-only view. Paused, denied and zero-budget sources remain unavailable.
    active={k:((100_000,when,no)if slots and when<=c.now and not no else (slots,when,no))
            for k,(slots,when,no) in c.providers.items()}
    view=choose(replace(c,capacity=100_000,providers=active))
    assert view['counts']['selected']==first['counts']['waiting']
    assert {k:v for k,v in first['counts'].items()if k!='selected'}=={k:v for k,v in view['counts'].items()if k!='selected'}
    wanted=(victim['venue'],victim['group'])
    for r in view['shortlist']:
        if (r['venue'],r['group'])!=wanted or r['asset']in seen:continue
        replacement=deepcopy(first)
        replacement['shortlist'][i]=r
        strict(c,replacement)
        return replacement,'replaced'
    return first,'unavailable'

def additions():
    z=replace(set_case('sole',n=5,slots=1),capacity=1,last={'g0a0':T-350})
    yield z,'replaced',('g0a1',)
    yield replace(z,tag='sole unseen',last={}),'fresh',('g0a0',)
    yield replace(z,tag='pause',providers={'V0':(1,T+3,False)}),'empty',()
    yield replace(z,tag='all seen',last={f'g0a{i}':T-399 for i in range(5)}),'unavailable',('g0a0',)
    q=z.rows
    yield replace(z,tag='conflict tied',rows=q+(patch(q[1],7,VOL),)),'replaced',('g0a2',)
    yield replace(z,tag='fresher shallow',rows=(q[0],patch(q[1],2,T-1),patch(q[1],5,P-1),q[2])),'replaced',('g0a2',)
    yield replace(z,tag='fresher shallow alone',rows=(q[0],patch(q[1],2,T-1),patch(q[1],5,P-1))),'unavailable',('g0a0',)
    yield replace(z,tag='single memory',rows=q[:2],last={**z.last,**{f'prior{i}':T-300 for i in range(99999)}}),'replaced',('g0a1',)
    other=patch(patch(q[1],0,'V1'),7,VOL*9)
    cat={**z.catalog,('V1',q[1][1]):z.catalog['V0',q[1][1]]}
    other=patch(other,3,1998)
    # A better alias at a different venue can remove the same-provider option.
    high=patch(q[0],7,VOL*10)
    better=patch(other,3,1999)
    full=replace(z,tag='no fallback to worse alias',rows=(high,q[1],better),catalog=cat,
                 providers={'V0':(1,0,False),'V1':(1,0,False)})
    yield full,'unavailable',('g0a0',)
    yield replace(full,tag='alias blocked',providers={'V0':(1,0,False),'V1':(1,0,True)}),'replaced',('g0a1',)
    yield replace(full,tag='no registered alternate',rows=(high,better)),'unavailable',('g0a0',)
    wrong={**cat,('V1',q[1][1]):('g0a1','other','USDT',1,True)}
    yield replace(full,tag='ambiguous classification',catalog=wrong),'unavailable',('g0a0',)
    yield replace(full,tag='further one real same venue',rows=(high,q[1],better,q[2])),'replaced',('g0a2',)
    crowded=next(c for _,c in extras()if c.tag=='alternate behind quota')
    assert ref(crowded)[1]=='unavailable'
    yield replace(crowded,tag='farther than two ranks'),'replaced',('g0a0','g0a4')
    highmem=next(c for _,c in extras()if c.tag=='memory 100000')
    yield replace(highmem,tag='too many seen'),'limit',('g0a0','g0a1')
    # Same group from two providers. The second, not first, provider must supply the replacement.
    base=set_case('provider of second',n=4,slots=1)
    z2=replace(base,rows=(base.rows[0],patch(base.rows[1],0,'V1'),base.rows[2],patch(base.rows[3],0,'V1')),
               catalog={**base.catalog,**{('V1',k[1]):m for k,m in base.catalog.items()}},
               providers={'V0':(1,0,False),'V1':(1,0,False)})
    yield z2,'replaced',('g0a0','g0a3')
    yield replace(z2,tag='only wrong venue behind second',rows=z2.rows[:-1]),'unavailable',('g0a0','g0a1')
    # Interleaving a third group cannot switch the first slot's group choice.
    row=replace(set_case('rotate sole',n=3,step=6,slots=1,group_count=3),capacity=3,
                turn=2,last={'g2a0':T})
    yield row,'replaced',('g2a1','g0a0','g1a0')

def evolving():
    for mode in ('six','twelve','uneven'):
        n_groups=12 if mode=='twelve'else 6
        slots=12//n_groups
        size=50 if mode=='twelve'else 100 if mode=='six'else 118
        prior={}
        for t in range(60):
            c=replace(set_case(f'{mode}_{t}',n=size,step=t,slots=slots,group_count=n_groups),capacity=12,last=prior.copy())
            if mode=='uneven':
                c=replace(c,rows=tuple(r for r in c.rows if r[0]!='V0' or int(r[1][1:])<10))
            assert len(c.rows)==600
            first=choose(c)
            out,kind=explore(c,first)
            assert len(out['shortlist'])==12
            assert Counter(r['group']for r in out['shortlist'])=={f'g{g}':slots for g in range(n_groups)}
            assert not any(c.now-prior[r['asset']]<300 for r in out['shortlist'] if r['asset']in prior)
            expected_status='fresh' if t<5 else 'unavailable' if mode=='uneven'and t%6==0 else 'replaced'
            assert expected_status==kind,(mode,t,kind)
            prior.update({r['asset']:c.now for r in out['shortlist']})
            yield mode,t,c,first,(out,kind),len(prior)
        assert len(prior)==(106 if mode=='uneven'else 115)

def precheck():
    answers={}
    for c,kind,names in additions():
        v,s=explore(c,choose(c))
        assert tuple(p['asset']for p in v['shortlist'])==names and s==kind,(c.tag,v,s,names,kind)
        answers[c.tag]=stamp(binary((v,s)))
    return answers
if __name__=='__main__':
    assert __debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)
    files=pins('SeatPlan.md','seat_ref.py','ExtraSeal.json','Shared-01.json','ReserveSeal.json','Reserve-01.json')
    assert files['Shared-01.json']=='164c6036febb5c14d8ff8e9b523cd653ef03c0cf2b22d9a0d79e29feb536f014'
    e=precheck()
    print(save(here/'SeatReference.json',dict(sources=files,predictions=e,coverage=dict(six=115,twelve=115,uneven=106))),len(e))
