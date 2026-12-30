"""Search for a change in current batch count when another source's ownership changes."""
import sys,asyncio,json,runpy,hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
sha=lambda b:hashlib.sha256(b).hexdigest()
assert __debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
assert sys.version_info[:2]==(3,12)
assert len(sys.argv) in (4,5)
assert sha((HERE/'probe.py').read_bytes())=='aa2bfba17b9a91bada73a8284666b276c92e475dff6ce2af118fd76cb03a4d82'
subfolder,tag,pin=sys.argv[1:4]
assert tag.isidentifier()
probe=runpy.run_path(str(HERE/'probe.py'))
Fixture,load,guard,labels,row,flow,A,BASE=(probe[k] for k in 'Fixture load guard labels row flow A BASE'.split())
root=(HERE.parent/subfolder).resolve()
assert root.is_relative_to(HERE.parent)
manifest=(root/'Manifest.json').read_bytes()
assert sha(manifest)==pin
matrix=json.loads(manifest)
root=root/'scratch'
for path,old in probe['ARCHIVE'].items():
    assert sha((root/path).read_bytes())==matrix[path]
    if old!=matrix[path]:
        assert path in ('data/feeds.py','data/public_context.py','data/direct_pools.py')

async def test(e):
    results={}
    for n in (0,1,2,27,28,29,30,31,55):
        for size in (28,29,30,31,32):
            for source in ('jup','ray','overflow','none'):
                z=Fixture(e)
                await z.ctx()
                z.clock.move(2)
                extra=labels(size,'l')
                options={source:[extra[-1]]} if source!='none' else {}
                res=await z.scan(profiles=labels(n),launch=[A]+extra,fetched=(A,extra[-1]),**options)
                results[f'queue_{source}_{n}_{size}']=res
    for routed in ('jup','ray','overflow','none'):
        for tip in (0,1,29,30,31):
            z=Fixture(e)
            await z.ctx()
            z.clock.move(2)
            other=labels(tip,'o')
            options={routed:[A]+other} if routed!='none' else {}
            results[f'shared_{routed}_{tip}']=await z.scan(profiles=['p'],fetched=[A]+other,**options)
    for s in (28,29,30,31,32):
        z=Fixture(e)
        await z.ctx()
        z.clock.move(2)
        for i,m in enumerate([A]+labels(s,'w')):
            z.a._watched[m]=e.f._WatchedPool(('pair-'+m,'pumpswap','USDC'),z.clock.now-34,
                z.clock.now-34,z.clock.now-34)
        results[f'watch_{s}']=await z.scan(profiles=['p'],fetched=[A]+labels(s,'w'))
    return results

async def run():
    sys.addaudithook(guard)
    original=load(BASE)
    before=await test(original)
    probe['ARCHIVE']['data/direct_pools.py']=matrix['data/direct_pools.py']
    after=await test(load(root))
    added=[]
    more_ids=[]
    for k,v in after.items():
        a,b=before[k]['groups'],v['groups']
        if len(a)<len(b):added.append(k)
        if sum(map(len,a))<sum(map(len,b)):more_ids.append(k)
        assert v['duplicate_count']==0
        assert before[k]['panel_reads']==v['panel_reads']==[0,1,2,3]
    result={'tool':sha(Path(__file__).read_bytes()),'manifest':pin,'additional_calls':added,'more_ids':more_ids,
            'cases':len(before),'original':before,'candidate':after}
    print(len(added),added[:10],len(more_ids))
    if added:
        name=added[0]
        print(name,before[name]['groups'],after[name]['groups'])
    blob=(json.dumps(result,sort_keys=True,separators=(',',':'))+'\n').encode()
    dest=HERE/(tag+'Saturation.json')
    if sys.argv[4:]==['--record']:
        with dest.open('xb') as f:f.write(blob)
    assert dest.read_bytes()==blob
    print(sha(blob))
if __name__=='__main__':asyncio.run(run())
