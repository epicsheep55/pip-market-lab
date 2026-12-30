"""Check native links and independently exercised client-side tab navigation."""
from pathlib import Path
from urllib.parse import urlsplit,unquote
from collections import Counter
from hashlib import sha256
import sys, json
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]/'outputs'
DESK=HERE.parents[1]/'pip-leap/architecture/desk'
def need(cond):
    if not cond:raise ValueError('unexpected navigation evidence')
def read(f,pin=None):
    need(f.resolve()==f and f.is_file() and f.stat().st_size<15000000)
    b=f.read_bytes()
    if pin:need(sha256(b).hexdigest()==pin)
    return b
read(DESK/'linkcheck.py','c49283bbbe433cecd888961db4a1b6fb0e74ed29794e4397c91cc106e2c41d1c')
sys.path.insert(0,str(DESK))
from linkcheck import Page,SEED
field=ROOT/'Pip-Leap/Field/Field.html'
def accept(target,ids,key,tested):
    if key in ids[target]:return 'native'
    if target==field and key in tested:return 'verified tab'
    raise ValueError('missing fragment '+target.name+' '+key[:40])
def main():
    evidence=json.loads(read(HERE/'Checked.json','a9a263ea32ffe25c7f4575a3d6ac732ad603c8843f0d9e3a1825f56a00f20ab4'))
    read(HERE/'check.cjs',evidence['source'])
    read(field,evidence['fileHash'])
    need(evidence['actions']==60 and evidence['widths']==[320,390,1366])
    keys=set(evidence['titles'])
    need(keys=={'quotes','wait','timing','four'})
    bad=0
    for target,key in [(field,'missing'),(field,'wait '),(SEED,'wait'),(SEED,'quotes'),(field,'FOUR')]:
        try:accept(target,{target:set()},key,keys)
        except ValueError:bad+=1
    need(bad==5)
    todo=[SEED];seen=set();pages={};frags=[];links=Counter()
    while todo:
        f=todo.pop()
        if f in seen:continue
        seen.add(f)
        need(f.is_relative_to(ROOT) and f.resolve()==f and f.is_file())
        if f.suffix.lower()not in {'.htm','.html'}:continue
        p=Page();p.feed(read(f).decode('utf-8-sig'));p.close()
        pages[f]=set(p.ids)
        need(len(pages[f])==len(p.ids))
        for href in p.hrefs:
            v=urlsplit(href)
            if v.scheme or v.netloc:
                links['external references']+=1;continue
            target=(f.parent/unquote(v.path)).resolve() if v.path else f
            need(target.is_relative_to(ROOT)and target.is_file())
            if v.path:todo.append(target);links['file links']+=1
            if v.fragment:frags.append((target,unquote(v.fragment)))
    exercised=set()
    for target,key in frags:
        if target in pages:
            kind=accept(target,pages,key,keys)
            links[kind]+=1
            if kind=='verified tab':exercised.add(key)
        else:links['file fragments']+=1
    need(exercised==keys)
    print('unique pages',len(pages),'other files',len(seen)-len(pages),dict(links))
    print('local checks 0 issues, 5 invalid fragments rejected')
if __name__=='__main__':main()
