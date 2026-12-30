"""Bounded synthetic elapsed times. Simulated monotonic quote completion vs enclosing gather."""
from pathlib import Path
import sys,json,asyncio,runpy
HERE=Path(__file__).resolve().parent
env=runpy.run_path(str(HERE/'lineage.py'))
probe,root,pin,tag,matrix,sha,inject=(env[k] for k in 'probe root pin tag matrix sha inject'.split())
Fixture,load,guard,labels,A,row,BASE,T,flow=(probe[k] for k in 'Fixture load guard labels A row BASE T flow'.split())
async def run(e):
    out={}
    for name,claim in (
        ('top',{'jup':[A]}),
        ('quiet',{'jup':[A],'rowchanges':{'volume_5m':700}}),
        ('ray',{'ray':[A],'rowchanges':{'dex_id':'raydium'}}),
        ('overflow',{'overflow':[A],'rowchanges':{'dex_id':'raydium'}}),
        ('overlap',{'ray':[A],'jup':[A]}),
        ('wrong',{'ray':[A],'jup':[A],'rowchanges':{'pair':'other'}}),
        ('regular',{'profiles':[A]}),
        ('none',{})):
        for timing in ('pre','cross','valid'):
            for delay in (0,0.25,1.999,2,2.001,2.5,120,121,299.999,300):
                for part in ('target','other'):
                    z=Fixture(e,anchors=[row(age=604800000-(350000 if timing=='valid' else 100))])
                    await z.ctx()
                    if timing=='pre':z.clock.move(1)
                    p=labels(30)
                    opt=claim.copy()
                    p+=opt.pop('profiles',[])
                    if part=='target':opt.update(after=delay)
                    else:opt.update(delay_other='p0',other_seconds=delay)
                    result=await z.scan(profiles=p,**opt)
                    assert result['duplicate_count']==0 and result['panel_reads']==[0,1,2,3]
                    assert max(map(len,result['groups']))<=30
                    key=f'{name}_{timing}_{part}_{delay}'
                    out[key]=dict(claim=name,timing=timing,delay=delay,part=part,
                        quoted=A in result['accepted'],watch=A in result['watched'],warm=A in result['warm'],
                        asked=A in sum(result['groups'],[]),sizes=list(map(len,result['groups'])))
    return out
async def main():
    sys.addaudithook(guard)
    probe['ARCHIVE']['data/direct_pools.py']=matrix['data/direct_pools.py']
    trials=await run(inject(load(root)))
    deviations=[]
    for k,r in trials.items():
        independent=r['claim'] in ('top','quiet','ray','overflow','overlap','wrong','none')
        expired=r['timing']=='pre' or r['timing']=='cross' and r['delay']>.1
        if not (independent and expired):continue
        if r['part']=='target' and r['delay']==2:continue
        active=r['claim'] not in ('none','wrong') and (r['delay']<2 if r['part']=='target' else r['delay']<=120)
        required=(active and r['claim']!='quiet',active and r['claim'] not in ('ray','overflow'),active and r['claim']=='quiet')
        observed=r['quoted'],r['watch'],r['warm']
        if required!=observed:deviations.append(k)
    receipt={'manifest':pin,'runner':sha(Path(__file__).read_bytes()),'cases':len(trials),'differences':deviations,
             'cases_by_duration':trials}
    blob=(json.dumps(receipt,sort_keys=True,separators=(',',':'))+'\n').encode()
    dest=HERE/(tag+'Timing.json')
    if sys.argv[4:]==['--record']:
        with dest.open('xb') as f:f.write(blob)
    assert dest.read_bytes()==blob
    print(sha(blob),len(trials),len(deviations),deviations[:16])
    for k in ('top_pre_target_2','top_pre_target_2.001','top_pre_other_2.5','top_pre_other_121','ray_pre_target_2.5'):
        print(k,trials[k])
if __name__=='__main__':asyncio.run(main())
