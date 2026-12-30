"""Build and verify a portable offline calendar from the reviewed study."""
from pathlib import Path
from hashlib import sha256
from html.parser import HTMLParser
from urllib.parse import unquote,urlsplit
from datetime import datetime,timezone
import csv,json,re,runpy,sys

P=Path(__file__).resolve().parent
ROOT=P.parents[4]
REPORT=ROOT/'outputs/Pip-Pulse/Starts.html'
PREFIX='../../work/pip-lab-v1/sprint50/operator/cohort/'
ITEMS=('Starts.csv','Summary.json','Agreement.json','Plan.md','Freeze.json','Review.md','match.py','starts.py',
       'Frame.html.txt','Panel.css','Panel.js','render.py','../../robust/restarts/Cases.csv','../../robust/restarts/Review.md',
       '../../robust/cohort_check/Check.json')
def digest(data):return sha256(data).hexdigest()
def encode(x):return (json.dumps(x,indent=1,sort_keys=True)+'\n').encode('ascii')
def read(n):return (P/n).read_text(encoding='utf8')
def save(p,data):
    with p.open('xb') as f:f.write(data)
def load(n):return json.loads(read(n))
class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links=[]
        self.ids=set()
    def handle_starttag(self,t,a):
        data=dict(a)
        if 'id' in data:
            assert data['id'] not in self.ids
            self.ids.add(data['id'])
        assert 'src' not in data
        if t=='a':self.links.append(data['href'])
def build():
    assert runpy.run_path(str(P/'match.py'))['compare']()==load('Agreement.json')
    for name,data in runpy.run_path(str(P/'starts.py'))['calculate']().items():
        assert (P/name).read_bytes()==data
    with (P/'Starts.csv').open('r',encoding='ascii',newline='') as f:
        rows=list(csv.DictReader(f))
    summary=load('Summary.json')
    assert len(rows)==560 and all(r['status']=='settled' for r in rows)
    overlap=load('../../robust/cohort_check/Check.json')
    assert overlap['common_calendar_months']==['2021-01','2021-02'] and overlap['disjoint_success_pairs']==0
    assert all(g['from_2022']==0 and not any(v['hit_every_month'] for v in g['tiers'].values()) for g in summary['groups'])
    fields='method horizon start end cost required ending fees drawdown_pct meets months_at_goal omitted_asset omitted_ending closed_sales'.split()
    model=dict(rows=[{k:r[k] for k in fields} for r in rows],groups=summary['groups'])
    text=json.dumps(model,ensure_ascii=True,allow_nan=False,separators=(',',':')).replace('<',r'\u003c')
    page=read('Frame.html.txt').replace('@@STYLE@@',read('Panel.css')).replace('@@SOURCE@@',PREFIX)
    page=page.replace('@@MODEL@@',text).replace('@@CODE@@',read('Panel.js'))
    assert '@@' not in page and page.count('<script>')==1 and 'connect-src \'none\'' in page
    links=Links()
    links.feed(page)
    for a in links.links:
        q=urlsplit(a)
        assert not q.scheme and not q.netloc and not q.query
        if q.path:
            dst=(REPORT.parent/unquote(q.path)).resolve()
            assert dst.is_file() and dst.is_relative_to(ROOT),q.path
        elif q.fragment:assert q.fragment in links.ids
    data=page.encode('utf8')
    return data,dict(sha256=digest(data),inputs={n:digest((P/n).read_bytes()) for n in ITEMS},rows=len(rows),
                orders=0,links=len(links.links),calculation='historical',groups=4)
if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    op,target,*rest=sys.argv[1:]
    assert re.fullmatch('[a-z0-9]{3,14}',target)
    folder=P/target
    out=folder/'Starts.html'
    page,info=build()
    if op=='stage':
        folder.mkdir()
        save(out,page)
        save(folder/'Ready.json',encode(info))
    assert page==out.read_bytes() and info==json.loads((folder/'Ready.json').read_bytes())
    if op=='publish':
        assert rest==[info['sha256']] and not REPORT.exists() and REPORT.resolve()==REPORT and not REPORT.is_symlink()
        save(REPORT,page)
        assert page==REPORT.read_bytes()
        save(folder/'Published.json',encode(dict(info,utc=datetime.now(timezone.utc).isoformat())))
    elif op=='check':
        assert page==REPORT.read_bytes() and load(target+'/Published.json')['sha256']==info['sha256']
    else:assert op=='stage'
    print(op,info['sha256'],info['rows'],info['links'])
