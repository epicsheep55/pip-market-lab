"""Candidate variant. Reuse all frozen tests, allowing only the third candidate source hash."""
import sys,asyncio,json,hashlib,runpy
from pathlib import Path
HERE=Path(__file__).resolve().parent
sha=lambda b:hashlib.sha256(b).hexdigest()
assert __debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
assert sys.version_info[:2]==(3,12)
assert len(sys.argv) in (4,5)
subfolder,tag,pin=sys.argv[1:4]
assert tag.isidentifier()
root=(HERE.parent/subfolder).resolve()
assert root.is_relative_to(HERE.parent)
manifest=(root/'Manifest.json').read_bytes()
assert sha(manifest)==pin
matrix=json.loads(manifest)
root=root/'scratch'
assert sha((HERE/'pressure.py').read_bytes())=='d8c44e276707dc4142d3ac6031331f0489e1d343624b3fe51e9e867e872e1f34'
press=runpy.run_path(str(HERE/'pressure.py'))
probe=press['scope']
for path,old in probe['ARCHIVE'].items():
    assert sha((root/path).read_bytes())==matrix[path]
    if old!=matrix[path]:
        assert path in ('data/feeds.py','data/public_context.py','data/direct_pools.py')
probe['ARCHIVE']['data/direct_pools.py']=matrix['data/direct_pools.py']
async def main():
    first=await probe['report'](root)
    pressure=await press['run'](root)
    for doc,label in ((first,tag),(pressure,tag+'Pressure')):
        doc.update(candidate_manifest=pin,wrapper=sha(Path(__file__).read_bytes()))
        packed=(json.dumps(doc,sort_keys=True,indent=1)+'\n').encode()
        dest=HERE/(label+'.json')
        if sys.argv[4:]==['--record']:
            with dest.open('xb') as f:f.write(packed)
        assert dest.read_bytes()==packed
        print(label,sha(packed),doc.get('fractional',''))
if __name__=='__main__':asyncio.run(main())
