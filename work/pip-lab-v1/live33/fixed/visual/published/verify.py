"""Verify only public publication bytes and the saved offline QA evidence, without starting a browser."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from urllib.parse import unquote,urlsplit
import json
import struct
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[5]
PUBLIC=ROOT/'outputs/Pip-Strategies'
PAGE='PriceComparison.html'
SIZE='EightDollars.html'
MAP='Roadmap.html'
OTHER='PriceChecks.html'
WIDTHS={320,365,390,470,471,500,501,540,541,720,721,730,731,735,736,900,901,975,976,1024,1280,1440}
sha=lambda f:sha256(f.read_bytes()).hexdigest()
data=lambda f:json.loads((HERE/f).read_bytes())


def verify():
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)
    owners=data('Owners.json')
    assert len(owners)==3 and {row['id'] for row in owners}=={'visual','precision','critic'}
    assert all((HERE/row['file']).is_file() and row['task'] for row in owners)
    assert run_path(str(HERE/'precision/verify.py'))['check']()
    run_path(str(HERE/'critic/review.py'),run_name='__main__')
    proof=data('Layout.json')
    assert not proof['external_requests'] and not proof['exceptions']
    assert proof['sources']=={n:sha(PUBLIC/n) for n in [PAGE,SIZE,MAP,OTHER]}
    assert len(proof['layouts'])==66 and len(proof['navigation'])==18
    expected={(w,s,d,'#references a' if s==MAP else 'nav a') for w in (390,1280) for s in (PAGE,SIZE,MAP)
              for d in ([PAGE,SIZE,OTHER] if s==MAP else {PAGE,SIZE,MAP}-{s})}
    expected.update((w,MAP,s,'.readout a') for w in (390,1280) for s in (PAGE,SIZE))
    assert {(n['width'],n['source'],n['target'],n['section']) for n in proof['navigation']}==expected
    assert len(proof['destinations'])==35
    for url in proof['destinations']:
        parts=urlsplit(url)
        assert not parts.netloc and not parts.scheme
        file=(PUBLIC/unquote(parts.path)).resolve()
        assert file.is_relative_to(ROOT) and file.is_file()
    for name in (PAGE,SIZE,MAP):
        rows=[x for x in proof['layouts'] if x['file']==name]
        assert {r['width'] for r in rows}==WIDTHS
        for row in rows:
            assert row['width']==row['page'] and not row['bad']
            if name==MAP:
                assert row['steps']==6 and row['position']==('below' if row['width']<=735 else 'beside')
                for key in (PAGE,SIZE,OTHER,'top/'+PAGE,'top/'+SIZE):
                    item=row['links'][key]
                    assert item['single'] and item['visible'] and not item['overlap']
            else:
                assert row['visible'] and set(row['urls'])=={PAGE,SIZE,MAP}-{name}
                assert row['cells']==(10 if name==PAGE else 0)
    assert len(proof['images'])==8
    for name,meta in proof['images'].items():
        path=HERE/name
        assert path.parent==HERE and sha(path)==meta['sha']
        assert struct.unpack('>II',path.read_bytes()[16:24])==(meta['width'],meta['height'])
    print('PASS 3 actual reports, 66 layouts, 35 roadmap targets, 18 local navigations and 8 screenshots')


if __name__=='__main__':
    verify()
