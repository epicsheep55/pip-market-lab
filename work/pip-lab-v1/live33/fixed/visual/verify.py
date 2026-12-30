"""Read-only check of the unapplied patch, independent counterexamples and offline render receipts."""
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import re
import runpy
import struct
import subprocess
import sys

HERE=Path(__file__).resolve().parent
load=lambda name:json.loads((HERE/name).read_bytes())
digest=lambda data:sha256(data).hexdigest()
fingerprint=lambda path:digest(path.read_bytes())
PIN='c6ad6c5ca28d7a9e36afa10ef291dc56ef1afcacc745f4038a26c74da74ee7c1'


def node(*cmd):
    result=subprocess.run(['node',*cmd],cwd=HERE,capture_output=True,encoding='utf8',timeout=100)
    assert not result.returncode,result.stderr[:300]
    return result.stdout


def check():
    assert sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site
    stage=runpy.run_path(str(HERE/'stage.py'))
    app=stage['APP']
    trial=stage['TRIAL']
    file=HERE/'stage'/app
    expected,delta=stage['compute']()
    assert expected==file.read_bytes() and digest(expected)==PIN
    assert delta==(HERE/'app.diff').read_bytes()
    assert load('Stage.json')==dict(file=app,baseline_sha256=stage['PIN'],proposal_sha256=PIN,delta_sha256=digest(delta))
    marker=b"document.addEventListener('click'"
    assert expected.split(marker,1)[1]==(trial/app).read_bytes().split(marker,1)[1]
    added='\n'.join(x[1:] for x in delta.decode().splitlines() if x.startswith('+') and not x.startswith('+++'))
    assert not re.search(r'\b(?:fetch|WebSocket|XMLHttpRequest|api|sessionStorage|localStorage|sendBeacon|eval)\b',added)
    owners=load('Owners.json')
    assert len(owners)==3 and {r['id'] for r in owners}=={'visual','precision','critic'}
    for row in owners:
        assert row['task'] and (HERE/row['file']).is_file()
    node('--check',file)
    for name,count in [('routes',77),('mixed',49),('boundary',55)]:
        result=json.loads(node('precision/'+name+'.cjs',file).strip().splitlines()[-1])
        assert result['sha256']==PIN and result['cases']==count and result.get('failed',result.get('failures'))==0
    assert '18 skip, defer' in node('critic/verify.cjs')
    data={x['name']:x for x in json.loads(node('render.cjs'))}
    assert len(data)==9 and all(row['unchanged'] for row in data.values())
    receipt=load('Layout.json')
    assert receipt['proposal_sha256']==PIN and receipt['external_requests']==receipt['clipped_warnings']==0
    assert receipt['renderer_sha256']==fingerprint(HERE/'render.cjs')
    assert receipt['screen_sha256']==fingerprint(HERE/'screen.py')
    assert set(receipt['assets'])=={'app.css','decision_review.css','manrope.woff2','index.html'}
    for name,value in receipt['assets'].items():
        assert value==fingerprint(trial/'dashboard/web'/name)
    records=receipt['layouts']
    assert len(records)==27 and {(r['width'],r['case']) for r in records}=={(w,n) for w in [320,390,1280] for n in data}
    plain=lambda x:unescape(re.sub(r'<[^>]+>','',x))
    for row in records:
        case=data[row['case']]
        assert min(row['summaryFont'],row['detailFont'])>=13 and row['iconOverhang']<=3
        assert row['summary']==plain(case['note']) and 'Quote checks do not authorize a trade.' in row['summary']
        assert row['label'] in plain(case['row'])
        details=re.findall(r'</button><p>(.*?)</p>',case['detail'])
        assert details and row['all']==list(map(plain,details))
    assert set(receipt['images'])=={s+d+'.png' for s in ('Phone','Desktop') for d in ('','Detail')}
    for name,meta in receipt['images'].items():
        png=(HERE/name).read_bytes()
        assert digest(png)==meta['sha256'] and png[:8]==b'\x89PNG\r\n\x1a\n'
        assert struct.unpack('>II',png[16:24])==(meta['width'],meta['height'])
    print('PASS',PIN[:12],'181 display cases, independent counterexamples, 27 measured layouts, 4 screenshots')
    if '--compat' in sys.argv:
        runpy.run_path(str(HERE/'compat.py'))['check']()


if __name__=='__main__':
    check()
