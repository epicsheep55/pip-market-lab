"""Stage and compare a self-contained dashboard. Publish only reviewed bytes."""
from pathlib import Path
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlsplit
import runpy,sys,json,re
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[4]
OUTPUT=ROOT/'outputs/Pip-Pulse/StockLab.html'
REL='../../work/pip-lab-v1/pulse33/operator/later/'
def check(value):
    if not value:raise ValueError('dashboard evidence mismatch')
def load(name):return json.loads((HERE/name).read_bytes())
def digest(raw):return sha256(raw).hexdigest()
def freeze(p,raw):
    with p.open('xb') as f:f.write(raw)
def make():
    a=load('Agreement.json')
    check(a==runpy.run_path(str(HERE/'agree.py'))['verify']())
    check(a['positive_without_best']==[] and a['best_at_5']==a['best_at_20']=='defensive' and not a['reached_average'])
    r=load('Monthly.json')
    check(sum(g['5']['total_change']>0 for g in r['accounts'].values())==3)
    check(max(abs(row['net']) for g in r['accounts'].values() for h in g.values() for row in h['months'])<=4000)
    tm=load('TimeMachine.json')
    check(tm['mc']['seed']==19 and tm['mc']['pool_sessions']==40 and tm['mc']['replays']==10000 and
          [tm['mc'][k] for k in ('p_target','p_stop','p_neither','p_green')]==[.4122,.5201,.0677,.4451])
    check(tm['verdict'] in (HERE/'SkillOutput.txt').read_text(encoding='utf8'))
    model=dict(accounts=r['accounts'],start=r['start'],targets=load('targets.json'))
    raw=(HERE/'Frame.html.txt').read_text(encoding='utf8')
    for key,s in [('CSS',(HERE/'screen.css').read_text(encoding='utf8')),
                  ('LAB',REL),('VERDICT',escape(tm['verdict'])),
                  ('DATA',json.dumps(model,ensure_ascii=True,allow_nan=False,separators=(',',':')).replace('<','\\u003c')),
                  ('JS',(HERE/'screen.js').read_text(encoding='utf8'))]:
        check('@@'+key+'@@' in raw)
        raw=raw.replace('@@'+key+'@@',s)
    check('@@' not in raw and raw.count('<script>')==1 and raw.count('</script>')==1)
    p=Links()
    p.feed(raw)
    p.close()
    for k in p.urls:
        u=urlsplit(k)
        check(not u.scheme and not u.netloc)
        if u.path:
            dest=(OUTPUT.parent/u.path).resolve()
            check(dest.is_relative_to(ROOT) and dest.is_file())
        else:check(u.fragment in p.ids)
    encoded=raw.encode('utf8')
    proof=dict(sha256=digest(encoded),ids=len(p.ids),links=len(p.urls),research_only=True,orders=0,
               inputs={k:digest((HERE/k).read_bytes()) for k in ('Source.json','Agreement.json','Monthly.json',
                        'targets.json','TimeMachine.json','screen.js','screen.css','Frame.html.txt','render.py')})
    return encoded,(json.dumps(proof,sort_keys=True,indent=2)+'\n').encode()
class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids=set()
        self.urls=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        check('src' not in a)
        if 'id' in a:
            check(a['id'] not in self.ids)
            self.ids.add(a['id'])
        if tag=='a':self.urls.append(a['href'])
def run(op,folder,approved=None):
    check(op in ('stage','publish','check') and re.fullmatch('[a-z][a-z0-9]{1,12}',folder))
    place=HERE/folder
    raw,proof=make()
    if op=='stage':
        place.mkdir()
        freeze(place/'StockLab.html',raw)
        freeze(place/'Ready.json',proof)
    check((place/'StockLab.html').read_bytes()==raw and (place/'Ready.json').read_bytes()==proof)
    if op=='publish':
        check(approved==digest(raw) and not OUTPUT.exists() and OUTPUT.resolve()==OUTPUT and not OUTPUT.is_symlink())
        freeze(OUTPUT,raw)
        check(OUTPUT.read_bytes()==raw)
        freeze(place/'Published.json',proof)
    if op=='check':
        check((place/'Published.json').read_bytes()==proof and OUTPUT.read_bytes()==raw)
    print(OUTPUT.name,digest(raw))
if __name__=='__main__':run(*sys.argv[1:])
