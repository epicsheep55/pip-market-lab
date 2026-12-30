"""Exercise all states in memory. Only visibly labelled test pages can be saved."""
import sys,io,zipfile,subprocess,tempfile
from pathlib import Path
from verify import need,sha
import measure as m,one,origin,verify as v,view,publish
OPTIONS=('full','partial','empty','lone')
def examples(book,case):
    need(case in OPTIONS)
    packets={}
    for name,g in book.items():
        rec=dict(group=name,plan=v.PIN,status='no reading')
        if case!='empty':
            t=g['opening']+86400+130
            rows={}
            first=set(next(iter(one.spec(book)['controls'].items())))if case=='lone'else None
            for i,r in enumerate(g['rows']):
                if case=='partial'and i%4==0:continue
                if case=='lone' and (i>0 if name=='pilot'else r['symbol'] not in first):continue
                # Shapes only, no forecasts. Fixed arithmetic for repeatable rendering tests.
                p=r['start']['ask']
                ask=p*(1.02+((i*7)%17-8)/120)
                rows[r['symbol']]=dict(at=t-5,ask=ask,bid=ask*.9992)
            rec.update(request=t,status='received',receipt=t+1,ticks=rows)
        packets[name]=rec
    return packets
def fixtures(name):
    need(name.isascii()and name.isalnum()and len(name)<13)
    book=one.verify(v.PIN)
    out=view.BASE/('qa-'+name)
    need(out.resolve()==out)
    out.mkdir(exist_ok=True)
    for key in OPTIONS:
        rec=examples(book,key)
        files,z=publish.model_inputs(book,rec)
        model=view.show(book,rec,z,example=True)
        if key=='full':need(model['count']==120)
        if key=='empty':need(model['priced']==model['count']==0)
        if key=='lone':need(model['count']==1 and model['summary']['fresh']['n']==1)
        if key=='partial':need(0<model['count']<120)
        page=view.page(model,'0'*64)
        need(b'Synthetic check only'in page)
        file=out/(key+'.html')
        if not file.exists():
            with file.open('xb')as f:f.write(page)
        need(view.raw(file)==page)
        print(key,model['count'],len(page))
def localtest():
    book=one.verify(v.PIN)
    for key in ('full','partial','empty'):
        rec=examples(book,key)
        files,z=publish.model_inputs(book,rec)
        stream=publish.archive(files)
        need(stream==publish.archive(files))
        with tempfile.TemporaryDirectory()as tmp:
            root=Path(tmp).resolve()
            with zipfile.ZipFile(io.BytesIO(stream),'r')as inp:
                for k in sorted(v.NAMES|{'SHA256SUMS'}):
                    with (root/k).open('xb')as f:f.write(inp.read(k))
            proc=subprocess.run([sys.executable,'-I','-B','verify.py'],cwd=root,capture_output=True,timeout=12)
            if proc.returncode!=0:raise AssertionError(proc.stderr[-600:])
            need(b'Verified 326 markets'in proc.stdout)
        changed=0
        for k in sorted(v.NAMES):
            bad=files|{k:files[k]+b'!'}
            need(v.sums(bad)!=v.sums(files))
            if k in {'Readme.md','test_archive.py','verify.py'}:continue
            try:v.verify(bad)
            except Exception:changed+=1
            else:raise AssertionError(k)
        print(key,'extracted kit passed',len(v.NAMES),'checksum edits refused',changed,'recomputation edits refused')
if __name__=='__main__':
    if sys.argv[1:]==['test']:localtest()
    elif len(sys.argv)==3 and sys.argv[1]=='make':fixtures(sys.argv[2])
    else:raise SystemExit(2)
