"""Read-only synthetic reproduction. No study files or browser needed."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import struct
import sys

HERE=Path(__file__).resolve().parent
read=lambda name:json.loads((HERE/name).read_bytes())
digest=lambda path:sha256(path.read_bytes()).hexdigest()


def check():
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    owners=read('Owners.json')
    assert len(owners)==3 and {r['id'] for r in owners}=={'visual','precision','critic'}
    assert all(r['task'] and (HERE/r['file']).is_file() for r in owners)
    ns=run_path(str(HERE/'render.py'))
    field=ns['FIELD']
    pins=json.loads((field/'Reader.json').read_bytes())['files']
    assert all(digest(field/k)==pins[k] for k in ['second.py','controls/adapter.py','../protocol/accounting.py','../protocol/controls/schedule.py'])
    verifier=run_path(str(HERE/'precision/verify.py'))
    assert verifier['verify']()
    assert run_path(str(HERE/'critic/review.py'))['run']()
    proof=read('Layout.json')
    assert proof['renderer']==digest(HERE/'render.py')
    assert proof['external_requests']==proof['exceptions']==0
    widths=[320,390,500,501,720,721,860,1280]
    examples=run_path(str(HERE/'precision/examples.py'))['examples']()
    assert set(examples)=={'mixed','missing'} and len(proof['layouts'])==16
    assert len(proof['images'])==4 and len(proof['samples'])==2
    reader=ns['reader']
    for sample,study in examples.items():
        raw=reader['canonical'](study)
        result=reader['calculate'](raw)
        sample_file=HERE/(sample.title()+'.html')
        html=ns['render'](raw)
        assert sample_file.read_bytes()==html.encode() and proof['samples'][sample_file.name]==digest(sample_file)
        reviewed=ns['render'](raw,reader['canonical'](result))
        assert reviewed==html.replace('Synthetic example','Neutral reference record')
        assert verifier['check'](sample,html)
        groups=[g for r in result['rounds'] for g in r['groups']]
        rows=[r for r in proof['layouts'] if r['sample']==sample]
        assert [r['width'] for r in rows]==widths
        for row in rows:
            assert not row['bad'] and row['page']==row['width'] and row['synthetic'] and not row['blank']
            assert row['rounds']==3 and row['positions']==12 and row['groups']==len(groups)
            assert row['unassigned']==sum(g['availability'] is None for g in groups)
            if row['width'] in (390,1280):
                image=HERE/(sample.title()+('Phone' if row['width']==390 else 'Desktop')+'.png')
                assert digest(image)==proof['images'][image.name]
                assert struct.unpack('>II',image.read_bytes()[16:24])==(row['width'],row['height'])
    print('PASS 16 layouts, 4 screens, two synthetic studies reproduced from exact inputs')


if __name__=='__main__':
    check()
