"""Build an offline review view. Use fictional data alone unless independently reconciled."""
from pathlib import Path
from urllib.parse import quote
import json, hashlib, runpy, sys, os, re
F=Path(__file__).resolve().parent
P=F.parents[1]
LAB=P.parent
ROOT=LAB.parents[1]
PUBLIC=ROOT/'outputs/Pip-Strategies'
T=P/'evidence/round49'
B=P/'evidence/round52'
PIN='a3cd687f3d5d76b4fd3b95a5d80c68ba11d0ec88521c8ffd93e2c8d1693fcd8f'
H={}
def read(p):
    assert p.resolve()==p and p.is_relative_to(ROOT)and p.is_file()and 0<p.stat().st_size<4_000_000
    b=p.read_bytes();dig=sha(b)
    assert H.setdefault(p.relative_to(ROOT).as_posix(),dig)==dig
    return b
def sha(b):return hashlib.sha256(b).hexdigest()
def h(p):return sha(read(p))
def obj(p):return json.loads(read(p))
def raw(x):return (json.dumps(x,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
def keep(p,b,create):
    assert p.resolve()==p and p.parent in (F,PUBLIC)
    if create:
        with p.open('xb')as o:o.write(b)
    assert read(p)==b
    return sha(b)
def make(mode):
    assert h(F/'read.py')==PIN
    base=runpy.run_path(str(F/'read.py'))
    base['pins']()
    for item in obj(T/'Pin.json'):read(T/item)
    factory=runpy.run_path(str(T/'feed.py'))
    demo=obj(T/'syntheticExample.json')
    assert demo['fictional']is True and factory['from_bytes'](raw(demo['model']['rows']))==demo['model']
    real=None
    links={'home':PUBLIC/'Roadmap.html','fake':T/'Review.md','contract':T/'progress_bars/Contract.md'}
    if mode=='record':
        assert not (F/'Missing.json').exists() and not(F/'Unverified.json').exists()
        info=obj(F/'Agreement.json')
        assert info['accepted_display']is True and info['orders']==0 and not info['authority']
        assert info['model_hash']==h(F/'Example.json')and info['input_hash']==h(F/'Rows.json')
        assert info['independent']==h(B/'Result.json') and info['check']==h(F/'verify.py')
        independent=obj(B/'Result.json')
        real=obj(F/'Example.json')
        assert real['fictional']is False
        assert raw(real['model'])==raw(independent['model'])==raw(factory['from_bytes'](read(F/'Rows.json')))
        links.update(check=F/'README.md',method=F/'Plan.md')
    for f in links.values():read(f)
    # The roadmap link stays live as successive versions are published.
    H.pop((PUBLIC/'Roadmap.html').relative_to(ROOT).as_posix(),None)
    def page(place):
        data=dict(example=demo,observed=real,links={k:quote(os.path.relpath(v,place).replace('\\','/'))for k,v in links.items()})
        src=read(F/'Reviews.html').decode()
        assert src.count('@@PACKET@@')==1
        j=json.dumps(data,sort_keys=True,separators=(',',':'),allow_nan=False)
        return src.replace('@@PACKET@@',j.replace('<',r'\u003c')).encode()
    return page(F),page(PUBLIC)
def task(action,mode,*args):
    assert action in ('preview','install','verify')and mode in ('demo','record')
    for fixed in ('reviews.py','reviews_layout.cjs','read.py','Reviews.html'):read(F/fixed)
    draft,page=make(mode)
    x,y=sha(draft),sha(page)
    dp=F/('Draft-'+x[:12]+'.html')
    fp=PUBLIC/'ScanReview.html'
    if action=='preview':
        assert not args
        keep(dp,draft,not dp.exists())
        print(x,y)
        return
    assert [x,y]==list(args)
    keep(dp,draft,False)
    def qa(k,status):
        a=obj(F/('QA-'+k[:12]+'-'+status+'.json'))
        assert a['pin']==k and a['reader']==h(F/'reviews_layout.cjs')
        assert len(set(a['widths']))>=8 and a['sources']==(2 if mode=='record' else 1)
        assert a['views']>0 and a['inspected']>0 and a['tested_rows']>0
        assert a['no_requests'] and a['privacy_mode']
    qa(x,'draft')
    if action=='install':
        assert not fp.exists()
        temp=PUBLIC/('ScanReview-'+y[:12]+'.tmp')
        keep(temp,page,True)
        H.pop(temp.relative_to(ROOT).as_posix())
        # This project is on Windows. Do not replace a file another user created.
        assert os.name=='nt' and not fp.exists()
        os.rename(temp,fp)
    keep(fp,page,False)
    if action=='verify':qa(y,'installed')
    report=F/('Source-'+y[:12]+'.json')
    sources={k:v for k,v in H.items()if not k.endswith('-installed.json')}
    seal=raw(dict(sources=sources,draft=x,page=y,mode=mode,live_authority=False,orders=0))
    print(y,keep(report,seal,action=='install'))
if __name__=='__main__':
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and sys.version_info[:2]==(3,12)
    task(*sys.argv[1:])
