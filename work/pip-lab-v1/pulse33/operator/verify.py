"""Offline checks from the 30 December release. No browser, network or portfolio lookup."""
from pathlib import Path
import json,runpy
from urllib.parse import urlsplit,unquote
from html.parser import HTMLParser
from hashlib import sha256

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
ROOT=HERE.parents[3]
OUT=ROOT/'outputs'/'Pip-Pulse'
def load(p):return json.loads((BASE/p).read_bytes())
def run(p):return runpy.run_path(str(BASE/p))
def sha(x):return sha256(x).hexdigest()
def need(x,reason):
    if not x:raise ValueError(reason)
class Anchors(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag=='a':
            h=dict(attrs).get('href')
            if h:self.links.append(h)
def verify():
    people=run('operator/facts.py')['team']()
    roles=[p for t in people for p in t['crew']]
    need(len(people)==11 and len(roles)==33,'Contributors')
    need(load('operator/TenCheck.json')==load('evidence50/ten/TenProof.json'),'Ten-job proof')
    audit=run('evidence50/ten/close.py')['audit']()
    need(audit==load('evidence50/ten/Closed.json'),'Cash-flow audit')
    prices=run('operator/paper/verify_release.py')['run']()
    need(prices==load('operator/paper/Release.json'),'Stock proof')
    review=run('visual/roundtrip/release/verify.py')['validate']()
    need(json.loads(json.dumps(review,allow_nan=False))==load('visual/roundtrip/release/Evidence.json')and review['status']=='passed','Browser evidence')
    pages=run('operator/render.py')['pages'](True,True)
    need(set(pages)==set(review['pages']['sha256']) and len(pages)==5,'Missing pages')
    checked={}
    for name,raw in pages.items():
        saved=(OUT/name).read_bytes()
        need(raw==saved==(HERE/'release1'/name).read_bytes(),'Published bytes differ')
        need(sha(saved)==review['pages']['sha256'][name],'Independent fingerprint')
        a=Anchors()
        a.feed(saved.decode('utf8'))
        links=0
        for href in a.links:
            u=urlsplit(href)
            if u.scheme:continue
            if not u.path:continue
            src=(OUT/unquote(u.path)).resolve()
            need(not u.netloc and src.is_relative_to(ROOT) and src.is_file(),f'Missing reference {name} {href}')
            links+=1
        checked[name]={'sha256':sha(saved),'relative_links':links}
    batch=load('operator/Ten.json')
    need(batch['worker_count']==10 and batch['all_overlapped']and batch['orders']==0,'Batch verification')
    return {'research_only':True,'orders':0,'pages':checked,'jobs':len(batch['jobs']),
            'job_receipt':sha((HERE/'Ten.json').read_bytes()),'duration_shared_ms':batch['simultaneous_window_ms'],
            'research_teams':len(people),'documented_contributors':len(roles),'snapshots_checked':review['screenshots'],
            'stock_proof':sha((HERE/'paper/Release.json').read_bytes())}
if __name__=='__main__':
    value=verify()
    if (HERE/'Published.json').exists():need(value==load('operator/Published.json'),'Release mismatch')
    print(json.dumps(value,sort_keys=True,indent=2))
