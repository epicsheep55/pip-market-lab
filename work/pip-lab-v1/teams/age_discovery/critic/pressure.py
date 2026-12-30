"""Synthetic alternatives. No code changes to the archived variant."""
from __future__ import annotations
import asyncio,hashlib,json,runpy,sys
from collections import Counter
from pathlib import Path
HERE=Path(__file__).resolve().parent
sha=lambda b:hashlib.sha256(b).hexdigest()
assert sha((HERE/'probe.py').read_bytes())=='aa2bfba17b9a91bada73a8284666b276c92e475dff6ce2af118fd76cb03a4d82'
scope=runpy.run_path(str(HERE/'probe.py'))
load,guard,Fixture,row,labels,flow,A,BASE=(scope[k] for k in 'load guard Fixture row labels flow A BASE'.split())

def variants():
    # A first, A ranked thirtieth or thirty-first, valid and invalid reserve owners.
    for n in (0,1,28,29,30,31):
        regular=labels(n)
        for label,kw in (
          ('alone',{}),
          ('top',{'jup':[A]}),
          ('topquiet',{'jup':[A],'rowchanges':{'volume_5m':750}}),
          ('topbad',{'jup':[A],'rowchanges':{'pair':'other'}}),
          ('top30',{'jup':labels(29,'j')+[A]}),
          ('top31',{'jup':labels(30,'j')+[A]}),
          ('direct',{'ray':[A],'rowchanges':{'dex_id':'raydium'}}),
          ('directbad',{'ray':[A],'rowchanges':{'dex_id':'raydium','pair':'other'}}),
          ('directwrong',{'ray':[A]}),
          ('directoverlap',{'ray':[A],'jup':[A]}),
          ('reserve',{'overflow':[A],'rowchanges':{'dex_id':'raydium'}}),
          ('direct31',{'ray':labels(30,'r'),'overflow':[A],'rowchanges':{'dex_id':'raydium'}}),
          ('gecko',{'gecko':[A]}),
          ('queue',{'launch':[A]}),
          ('profile',{'profiles':regular+[A]}),
          ('held',{'held':[A]}),
          ('watch_due',{'prior':True}),
          ('watch_rest',{'prior':True,'elapsed':5}),
          ('watch_wrong',{'prior':True,'rowchanges':{'pair':'other'}}),
          ('watch_noquote',{'prior':True,'fetched':[]}),
          ('late_flow',{'panel':{'trend':[flow(m) for m in labels(30,'f')+[A]]},'idle':['f29']}),
          ('late_flowquiet',{'panel':{'trend':[flow(m) for m in labels(30,'f')+[A]]},'idle':['f29'],'rowchanges':{'volume_5m':500}}),
          ('late_flowdown',{'panel':{'trend':[flow(m) for m in labels(30,'f')+[A]]},'idle':['f29'],'rowchanges':{'buys_5m':10,'sells_5m':40}}),
          ('late_flow30',{'panel':{'trend':[flow(m) for m in labels(58,'f')+[A]]},'idle':['f29']}),
          ('late_flow31',{'panel':{'trend':[flow(m) for m in labels(59,'f')+[A]]},'idle':['f29']}),
          ('mixed',{'anchors':[row(k,age=900000) for k in 'bcde'],'fetched':list('abcde')}),
          ('quiet',{'panel':{'launch':[row(m,age=900000) for m in labels(30,'h')]},'idle':['h29'],'fetched':[A,'h29']}),
          ('quiet_multi',{'panel':{'launch':[row(m,age=900000) for m in labels(30,'h')]},'idle':['h29'],'anchors':[row('b',age=900000)],'fetched':[A,'h29','b']}),
        ):
            yield f'{label}_{n}',dict({'profiles':regular},**kw)

async def scan(e,kw,mode):
    opt=kw.copy()
    prior=opt.pop('prior',False)
    t=opt.pop('elapsed',32 if prior else 2)
    age=604800000-1000
    if mode=='cross':age=604800000-t*1000-1000
    if mode=='valid':age=604800000-359000
    anchor=[] if mode=='remove' else [row(age=age)]
    z=Fixture(e,anchors=anchor+opt.pop('anchors',[]),**opt.pop('panel',{}))
    await z.ctx()
    if prior:
        first=await z.scan(profiles=[A])
        assert first['watched']==[A]
    z.clock.move(t)
    z.a._quiet_leads=dict.fromkeys(opt.pop('idle',[]),z.clock.now-1)
    r=await z.scan(**opt,after=2 if mode=='cross' else 0)
    assert r['panel_reads']==[0,1,2,3]
    assert r['duplicate_count']==0
    w=z.a._watched.get(A)
    return dict(size=list(map(len,r['groups'])),ids=sha(json.dumps(r['groups']).encode())[:16],
                priced=A in sum(r['groups'],[]),accepted=r['accepted'],watched=r['watched'],warm=r['warm'],
                resting=r['resting'],listed=w.listed_at-1800000000 if w else None,
                latest=w.latest_at-1800000000 if w else None,checked=w.checked_at-1800000000 if w else None)

async def run(root):
    sys.addaudithook(guard)
    e=load(root)
    result={}
    for title,opt in variants():
        result[title]={mode:await scan(e,opt,mode) for mode in ('valid','stale','cross','remove')}
    return dict(input=e.hashes,probe=sha((HERE/'probe.py').read_bytes()),tool=sha(Path(__file__).read_bytes()),pairs=result)

if __name__=='__main__':
    assert len(sys.argv) in (3,4)
    target,name=sys.argv[1:3]
    assert name.isidentifier()
    root=BASE if target=='base' else (HERE.parent/target).resolve()
    r=asyncio.run(run(root))
    packed=(json.dumps(r,sort_keys=True,indent=1)+'\n').encode()
    path=HERE/(name+'.json')
    if sys.argv[3:]==['--record']:
        with path.open('xb') as f:f.write(packed)
    assert path.read_bytes()==packed
    delta=Counter()
    for title,case in r['pairs'].items():
        a,b=case['stale']['size'],case['remove']['size']
        delta[len(b)-len(a)]+=1
    print(sha(packed),len(r['pairs']),dict(delta))
