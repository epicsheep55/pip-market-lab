"""Construct, release and verify the static fee calculator from local inputs."""
import base64
import hashlib
import json
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parent
DAY=LAB.parent.parent/'outputs'/'Pip-Day'
NAME='Costs.html'
LINKS={
    'FirstChecks.html':'393b845fb6d93a127c59e5f5fb1866952388a77d8a59fc1ea629c2e6a2d32f06',
    'Morning.html':'824ad9a5c063d23739ba021cd087d1d0c200cdda3d621abc93c223a58e11511f',
    '../../work/pip-lab-v1/chart_cost/Fixed.md':'287b43a12ed08043a07f4ddbab5cdb85fc5428e831d0de6f555bc41842fd1823',
}
PINS={
    'move_view/Plan.md':'8dabe963ebf87e262a61bc552e1cfc3963982096a46855b5564b49a9e2ffee80',
    'teams/hurdle_display/Expected.json':'cb0fe90b1d87f8c4cbb40a08c6170bd7cc84ffff66f3d0c204f171a2dfe6f2fc',
    'teams/hurdle_display/Checked.json':'58dd02217ddeea91be50d0eb0240e9d5f0c59cff2ddeaa6293e88b20a325ced3',
    'chart_cost/Thresholds.json':'3d00c1aa486021918fad0ee75f3c2414a8dbeadf4653c241c3e5ae09506ecd7f',
    '../pip-marks/dashboard/web/manrope.woff2':'8c2def024c1bf31aacf3624ae3c4d701269b4ec3dc765c04830839f0d36b2d9e',
    '../../outputs/Pip-Day/manrope-LICENSE.txt':'638bcd49dc65d44e9b7c427147ace7929dce7f1b51ea36c841c00c1fd500df21',
}

def digest(b):
    return hashlib.sha256(b).hexdigest()

def receipt(path, data, write):
    assert path.parent.resolve() in [preview,DAY] and not path.is_symlink()
    if write and not path.exists():
        with path.open('xb') as f:
            f.write(data)
    assert path.read_bytes()==data

def encode(data):
    return (json.dumps(data,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()

def b64(raw):
    return base64.b64encode(raw).decode('ascii')

def check_qa(where):
    key=preview/('qa-'+where+'.json')
    q=json.loads(key.read_bytes())
    assert q['hash']==sha and q['where']==where and q['network']==0
    assert q['widths']>=25 and q['grid']==60015 and q['zoom']>=2 and q['fallback']>=2
    assert q['keyboard']>=50 and q['values']>=90 and q['links']>=75
    assert q['checker']==src['qa.cjs'] and q['fixture']==PINS['teams/hurdle_display/Expected.json']
    for width in [390,1440]:
        image=preview/f'{where}-{width}.png'
        assert image.read_bytes()[:8]==b'\x89PNG\r\n\x1a\n'
        assert digest(image.read_bytes())==q['screens'][str(width)]
    return digest(key.read_bytes())

assert __debug__
mode,*argument=sys.argv[1:]
assert mode in {'stage','publish','verify'}
assert DAY.is_dir() and DAY.resolve()==DAY
for directory,pins in [(LAB,PINS),(DAY,LINKS)]:
    for link,expected in pins.items():
        p=directory/link
        assert not p.is_symlink() and digest(p.read_bytes())==expected,link
src={name:digest((HERE/name).read_bytes()) for name in ['make.py','layout.html','cost.js','look.css','qa.cjs']}
text=(HERE/'layout.html').read_text(encoding='utf-8')
css=(HERE/'look.css').read_text(encoding='utf-8')
js=(HERE/'cost.js').read_text(encoding='utf-8')
font=(LAB/'../pip-marks/dashboard/web/manrope.woff2').read_bytes()
assert '</script' not in js and '</style' not in css and css.count('@@FONT@@')==1
css=css.replace('@@FONT@@',b64(font))
for marker,value in [('CSS',css),('JS',js),('DIGEST',b64(hashlib.sha256(js.encode()).digest()))]:
    assert text.count('@@'+marker+'@@')==1
    text=text.replace('@@'+marker+'@@',value)
assert '@@' not in text and 'https:' not in text and 'http:' not in text and text.count('<script>')==1
assert sorted(re.findall(r'href="([^"]+)"',text))==sorted(['#model',*LINKS])
page=text.encode()
sha=digest(page)
preview=HERE/('preview-'+sha[:12])
assert preview.resolve()==preview
if mode=='stage':
    assert not argument
    preview.mkdir(exist_ok=True)
else:
    assert argument==[sha]
receipt(preview/NAME,page,mode=='stage')
receipt(preview/'Inputs.json',encode({'hash':sha,'sources':src,'links':LINKS,'fixed':PINS}),mode=='stage')
if mode!='stage':
    original=check_qa('stage')
    receipt(DAY/NAME,page,mode=='publish')
    receipt(preview/'Published.json',encode({'name':NAME,'hash':sha,'stage_qa':original}),mode=='publish')
    if mode=='verify':
        checked=check_qa('live')
        receipt(preview/'Verified.json',encode({'name':NAME,'hash':sha,'stage_qa':original,'release_qa':checked}),True)
print(json.dumps({'phase':mode,'hash':sha,'bytes':len(page)}))
