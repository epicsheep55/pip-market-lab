"""Assemble verified public aggregates only. Never import an application or event reader."""
from datetime import datetime, timezone
from pathlib import Path
from hashlib import sha256
from types import SimpleNamespace
import json, re, runpy, sys, base64, os, urllib.parse
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
OUT=LAB.parents[1]/'outputs'/'Pip-Day'
AUDIT='teams/day_view_audit/'
EXTRA='teams/first_cost_replica/'
CHECK='f37d346748b231d0f54259f0278da4543a54820d793955414d9d4317ee481cfc'
FAKE='c78f2a23aed57689c608f7be4a8945f23a77007fd37cbfe79ce1bfdcc89674e3'
VERIFY='f56c3722cb89e3884242b821970d9e41a914d19151926c19f18b6fe17df2d3a9'
TABLE='9e66b12dfddd02a5d7d2fee79414c476de9b106a4c0ee9b77dbb791ccd080634'
DESIGN='b706f816dece8143bc1b7667a0f1f021969da3d6170c1eb3de3cc976fbca0f2e'
FONT='8c2def024c1bf31aacf3624ae3c4d701269b4ec3dc765c04830839f0d36b2d9e'
EARLY={'Pip-Checks/Checkpoint.html':'a6b13dd78d893679c02d82a94ca2d0653c87ab0ad7175cf1045ed6fe78b45fc1',
       'Pip-Replay/Start.html':'c872b6d0e60db91206c2e7d222879da35df347792317e4f713fbf05310f631e7'}
def need(ok,what='invalid source'):
    if not ok:raise ValueError(what)
def h(b):return sha256(b).hexdigest()
def grab(name,pin=None):
    p=LAB/name
    need(p.resolve()==p and p.is_file() and p.is_relative_to(LAB))
    b=p.read_bytes()
    if pin is not None:need(h(b)==pin,'digest '+str(name))
    return b
def code(name,pin):
    grab(name,pin)
    return SimpleNamespace(**runpy.run_path(str(LAB/name)))
def same(a,b):
    return json.dumps(a,sort_keys=True,allow_nan=False)==json.dumps(b,sort_keys=True,allow_nan=False)
def local_link(rel):
    path=LAB/rel
    need(path.resolve()==path and path.is_file() and path.is_relative_to(LAB))
    return '../../work/pip-lab-v1/'+urllib.parse.quote(rel)
def table():
    z=json.loads(grab(EXTRA+'thresholds.json',TABLE))
    ds=json.loads(grab('first_cost/Design.json',DESIGN))['method']
    need(z['calculation']==ds['files']['bound.py'] and sorted(z['grid'])==sorted(ds['cases']))
    return z['grid']
def costs(n,reader,parent,base,extra,proof,sources):
    verify=code(EXTRA+'replica.py',VERIFY)
    doc=reader.decode(grab(f'first_cost/Summary-{n}.json',extra))
    need(sorted(doc)==sorted("ids pin available parent counts projections".split()))
    need(doc['parent']==base and doc['pin']==DESIGN and len(doc['ids'])==n==len(parent['ids']))
    parts=[]
    miss=[]
    for i,(item,ref) in enumerate(zip(doc['ids'],parent['ids'])):
        filename=f'first_cost/Block-{i}.json'
        if item=='missing':
            need(not (LAB/filename).exists());miss.append(i)
            continue
        row=reader.decode(grab(filename,item))
        fname=f'screen_size/Block-{i}.json'
        need(sources[fname]==ref)
        anchor=reader.decode(grab(fname,ref))
        need((row['pin'],row['index'],row['parent'])==(DESIGN,i,ref))
        need((row['start'],row['end'])==(anchor['start'],anchor['end']))
        need(verify.verify_parent(row['counts'],anchor['result']))
        parts.append((i,row['counts']))
    need(doc['available']==len(parts))
    if parts:
        need(verify.verify_rollup(parts,doc['counts'],doc['projections']))
        if len(parts)==parent['available']:need(verify.verify_parent(doc['counts'],parent['summary']))
    else:
        need(doc['counts'] is None and doc['projections'] is None)
    audit=reader.decode(grab(f'first_cost/Review-whole{n}.json',proof))
    need(same(audit,dict(validator=VERIFY,study=DESIGN,inputs=doc['ids'],parent_ids=parent['ids'],
                         verified_blocks=len(parts),checked=extra)))
    return dict(available=len(parts),missing=miss,counts=doc['counts'],projections=doc['projections'],thresholds=table())
def links(n,i,stem):
    files=[('Decision totals',f'day/Summary-{i}.json'),('Same quantity',f'quote_lots/Total-{n}.json'),
           ('Purchase sizes',f'screen_size/Review-{n}.json'),('Setup costs',f'first_cost/Summary-{n}.json'),
           ('Independent review',AUDIT+stem+'.json'),('Setup verification',f'first_cost/Review-whole{n}.json'),
           ('Reading the results','day_view/Plan.md'),('First purchase assumptions','day_view/Cost supplement.md')]
    prior=[]
    for name,(k,v) in zip(('Trade checks','Small order replay'),EARLY.items()):
        path=OUT.parent/k
        need(path.resolve()==path and h(path.read_bytes())==v)
        prior.append([name,'../'+k])
    return prior+[[title,local_link(path)] for title,path in files]
def gather(mode,n,pins):
    need(n in [5,10])
    i,stem=(5,'First')if n==5 else (14,'Full')
    edition=f'{i}+{n}+{n}'
    c=code(AUDIT+'check.py',CHECK)
    checks=c.validators()
    if mode=='published':
        need(len(pins)==6 and all(re.fullmatch('[a-f0-9]{64}',p) for p in pins))
        day,lot,size,combined,extra,proof=pins
        sources=c.Sources()
        report=c.inspect(sources,checks,edition,(day,lot,size))
        need(c.encode(report)==grab(AUDIT+stem+'.json',combined))
        parent=c.decode(grab(f'screen_size/Review-{n}.json',size))
        added=costs(n,c,parent,size,extra,proof,report['sources'])
        detail=c.decode(grab(f'day/Summary-{i}.json',day))['complete']
        refs=links(n,i,stem)
    else:
        need(mode in ('complete','empty','mixed','missing')and not pins)
        f=code(AUDIT+'test.py',FAKE)
        mem,ids=f.fixture(edition,mode)
        report=c.inspect(c.Sources(mem),checks,edition,ids,c.due_time(edition))
        detail=c.decode(mem[f'day/Summary-{i}.json'])['complete']
        added=demo_cost(mode,n)
        refs=[]
    return dict(mode=mode,n=n,decisions=report['decisions'],quote_lots=report['quote_lots'],
                screen_size=report['screen_size'],detail=detail,costs=added,links=refs)
def demo_cost(mode,n):
    b=code('first_cost/bound.py','02fd443982374290d526c823a0e8e48cfdf4022d4c8e62caa64b3f9cf059c609')
    missing=list(range(n))if mode=='missing'else [3]if mode=='mixed'else []
    counts=b.empty() if len(missing)<n else None
    if mode in ('complete','mixed'):
        for g,items in counts.items():
            for k,r in items.items():
                r.update(n=5,plans={'unknown':1,'p420000':1,'p620000':1,'p740000':1,'p820000':1},recorded={'bound':5})
    if counts is not None:b.plain(counts)
    return dict(available=n-len(missing),missing=missing,counts=counts,
                projections=b.project(counts) if counts is not None else None,thresholds=table())
def html(data):
    font=LAB.parent/'pip-marks/dashboard/web/manrope.woff2'
    need(font.resolve()==font)
    raw=font.read_bytes();need(h(raw)==FONT)
    doc=grab('day_view/page.html').decode()
    data_text=json.dumps(data,sort_keys=True,ensure_ascii=True,allow_nan=False,separators=(',',':')).replace('<','\\u003c')
    css=grab('day_view/page.css').decode()
    if data['n']==10:
        css+='\n@media(min-width:1050px){#costs .controls{display:grid;grid-template-columns:repeat(3,minmax(0,1fr))}}\n'
    for token,value in (('CSS',css),('FONT',base64.b64encode(raw).decode()),
                        ('JS','\n'.join(grab('day_view/'+f+'.js').decode() for f in ('core','decisions','prices','setup','navigate'))),
                        ('OBSERVATIONS',data_text)):
        tag='@@'+token+'@@'
        need(doc.count(tag)==1,tag)
        doc=doc.replace(tag,value)
    need('@@'not in doc and 'https://'not in doc and 'http://'not in doc)
    return doc.encode()
def save(path,raw):
    need(path.resolve()==path and path.parent.resolve()==path.parent)
    if not path.exists():
        with path.open('xb')as f:f.write(raw)
    need(path.read_bytes()==raw,'existing artifact differs')
def run(args):
    need(sys.version_info[:2]==(3,12) and __debug__)
    action,mode,size,*args=args
    n=int(size)
    need(action in ('stage','publish','check') and (mode=='published'or action=='stage'))
    ready=action!='stage'
    expected=args.pop() if ready else None
    data=gather(mode,n,args);doc=html(data);digest=h(doc)
    font_file='manrope-LICENSE.txt'
    license_text=(LAB.parent/'pip-marks/dashboard/web'/font_file).read_bytes()
    need(h(license_text)=='638bcd49dc65d44e9b7c427147ace7929dce7f1b51ea36c841c00c1fd500df21')
    folder=HERE/('proof-'+digest[:12])
    file=('First.html' if n==5 else 'Start.html')if mode=='published'else 'Fixture.html'
    if not ready:
        if not folder.exists():folder.mkdir()
        save(folder/font_file,license_text)
        save(folder/file,doc)
    else:
        need(digest==expected and folder.resolve()==folder and (folder/file).read_bytes()==doc)
        need(OUT==OUT.resolve() and OUT.parent.is_dir())
        if action=='publish':
            if not OUT.exists():OUT.mkdir()
            save(OUT/font_file,license_text)
            save(OUT/file,doc)
        need((OUT/font_file).read_bytes()==license_text)
        need((OUT/file).resolve()==OUT/file and (OUT/file).read_bytes()==doc)
    print(action,digest,file,mode,n)
if __name__=='__main__':run(sys.argv[1:])
