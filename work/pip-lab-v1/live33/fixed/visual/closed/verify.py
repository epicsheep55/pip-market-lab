"""Read-only release check. Run in isolated Python 3.12 without site or bytecode."""
from pathlib import Path
from hashlib import sha256
from runpy import run_path
import struct
import json
import sys

HERE=Path(__file__).resolve().parent
load=lambda name:json.loads((HERE/name).read_bytes())
digest=lambda name:sha256((HERE/name).read_bytes()).hexdigest()


def verify():
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
    owners=load('Owners.json')
    assert len(owners)==3 and {x['id'] for x in owners}=={'visual','precision','critic'}
    assert all((HERE/x['file']).is_file() and x['task'] for x in owners)
    build=run_path(str(HERE/'build.py'))
    pages=build['documents']()
    one,two='PriceComparison.html','EightDollars.html'
    assert set(pages)=={one,two}
    for name,html in pages.items():
        assert (HERE/name).read_bytes()==html.encode()
    assert run_path(str(HERE/'precision/verify.py'))['check'](pages[one],pages[two])
    assert run_path(str(HERE/'critic/review.py'))['run']()
    receipt=load('Layout.json')
    assert receipt['external_requests']==receipt['exceptions']==0
    files={one,two,'Roadmap.html'}
    assert set(receipt['sources'])==files and len(receipt['images'])==4
    desired={(w,a,b) for w in [390,1280] for a in pages for b in files-{a}}
    assert len(receipt['navigation'])==8
    assert {(r['width'],r['source'],r['target']) for r in receipt['navigation']}==desired
    assert len(receipt['layouts'])==32
    for name in pages:
        assert receipt['sources'][name]==digest(name)
        rows=[r for r in receipt['layouts'] if r['file']==name]
        assert [x['width'] for x in rows]==[320,365,390,500,501,540,541,720,721,730,731,975,976,1024,1280,1440]
        for row in rows:
            w=row['width']
            assert row['page']==w and not row['bad'] and row['visible'] and set(row['urls'])==files-{name}
            assert [row[k] for k in ('rounds','slots','cells','noassign')]==([3,12,10,6] if name==one else [0]*4)
            if w in (390,1280):
                image=Path(name).stem+('Phone' if w==390 else 'Desktop')+'.png'
                assert digest(image)==receipt['images'][image]
                assert struct.unpack('>II',(HERE/image).read_bytes()[16:24])==(w,row['height'])
        print(name,digest(name))
    print('PASS exact approved input, 32 measured layouts, 8 local navigation tests and 4 captures')


if __name__=='__main__':
    verify()
