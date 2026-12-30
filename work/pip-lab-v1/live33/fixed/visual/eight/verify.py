"""Read-only picture, markup and source verification for this dated offline report."""
from pathlib import Path
from hashlib import sha256
import json
import runpy
import struct
import sys

HERE=Path(__file__).resolve().parent
load=lambda path:json.loads((HERE/path).read_bytes())
digest=lambda path:sha256(path.read_bytes()).hexdigest()


def check():
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    owners=load('Owners.json')
    assert len(owners)==3 and {r['id'] for r in owners}=={'visual','precision','critic'}
    assert all((HERE/r['file']).is_file() and r['task'] for r in owners)
    source=HERE/'EightDollars.html'
    text=source.read_text(encoding='utf8')
    independent=runpy.run_path(str(HERE/'precision/verify.py'))
    assert independent['check'](text) and independent['challenge'](text)==27
    assert runpy.run_path(str(HERE/'critic/review.py'))['run']()
    receipt=load('Layout.json')
    assert receipt['file']==source.name and receipt['sha256']==digest(source)
    assert receipt['external_requests']==receipt['exceptions']==0
    sizes=[320,360,365,366,390,428,540,541,730,731,768,975,976,1024,1280,1440]
    assert [r['width'] for r in receipt['layouts']]==sizes
    for r in receipt['layouts']:
        width=r['width']
        assert width==r['pageWidth'] and not r['bad']
        assert .799<r['ratio']<.801 and r['covered'] and r['sequence'] and r['noCredit']
        assert r['values']==['1/4','0/100','50¢','40¢','51.5¢','47.5¢','2.5¢','54¢']
        assert r['sizes']==(1 if width<=730 else 2)
        assert r['checks']==(1 if width<=540 else 2 if width<=975 else 4)
        assert r['evidence']==(1 if width<=975 else 3)
        if width in (390,1280):
            name='Phone.png' if width==390 else 'Desktop.png'
            image=HERE/name
            assert digest(image)==receipt['images'][name]
            assert struct.unpack('>II',image.read_bytes()[16:24])==(width,r['height'])
    print('PASS',source.name,digest(source),'27 source alterations rejected, 16 responsive widths and 2 images')


if __name__=='__main__':
    check()
