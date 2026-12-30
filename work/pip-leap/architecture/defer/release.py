"""Rebuild the all-local comparison and verify an unpacked copy before release."""
from audit import *
import zipfile,subprocess,tempfile,io
ROOT=D.parents[3]/'outputs/Pip-Leap/Deferrals'
TICKET=D.parent/'ticket'
def inventory(d):
    return ''.join(sha(v)+'  '+k+'\n'for k,v in sorted(d.items())).encode()
def kit(obj):
    obj['SHA256SUMS.txt']=inventory(obj)
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w')as z:
        for k,v in sorted(obj.items()):
            need(Path(k).name==k and k[0]!='.'and len(v)<10**6,'entry')
            e=zipfile.ZipInfo(k,date_time=(2026,12,27,0,0,0))
            e.create_system=3;e.external_attr=0o100644<<16
            z.writestr(e,v,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    res=out.getvalue()
    with tempfile.TemporaryDirectory(prefix='defer-test-')as td, zipfile.ZipFile(io.BytesIO(res))as z:
        where=Path(td).resolve()
        need(z.testzip()is None and z.namelist()==sorted(obj),'zip')
        for n in z.namelist():
            with (where/n).open('xb')as f:f.write(z.read(n))
        r=subprocess.run([sys.executable,'-B','-X','utf8','audit.py'],capture_output=True,cwd=where,
                  encoding='utf8',timeout=25)
        need(r.returncode==0 and 'Verified'in r.stdout,'audit '+r.stderr[:400])
        print(r.stdout.strip().splitlines()[0])
    return res
def compose(period):
    data=summary(period,TICKET)
    doc=encode(data)
    files={k:grab(D/k)for k in ['audit.py','test_tape.py','test_audit.py','Design.md','Defer.json','tape.py']}
    for row in data['blocks']:
        name=row['key']
        route=load(D.parent/'route_review'/('period-'+name+'.json'))
        need(route['zone']==row['span'],'study dates')
        fn='ticket-'+name+'.json'
        files[fn]=grab(TICKET/fn)
        fn='period-'+name+'.json'
        files[fn]=grab(D/fn)
    files['Deferrals.json']=doc
    files['count.source.txt']=grab(D/'count.py')
    out=kit(files)
    page=grab(D/'deferrals.html').decode()
    for part,item in [('@@STYLE@@',grab(D/'deferrals.css').decode()),('@@CODE@@',grab(D/'deferrals.js').decode()),
              ('@@DATA@@',doc.decode().replace('<','\\u003c'))]:
        need(page.count(part)==1,'template');page=page.replace(part,item)
    info=('Repeat checks in Pip\n====================\n\n'
          'Open Deferrals.html. Everything on the page runs offline and the controls change the view only.\n\n'
          'To audit the numbers, extract Deferrals-kit.zip into a new directory. From there run python -B audit.py '
          'with Python 3.11 or newer. This checks digests, quote counts against the archived order-size totals, '
          'aggregation, examples of timing and changes in price or pool size, and simulated replays.\n\n'
          'Design.md records how the first period informed the question before the later period closed. '
          'count.source.txt shows the original reader for inspection only. The raw scanner records and private '
          'account information are excluded. The kit checks released counts and code consistency. It cannot '
          'reconstruct historical decisions from the totals or verify the original market providers.\n')
    obj={'Deferrals.html':page.encode(),'Deferrals-kit.zip':out,'Deferrals.json':doc,'Readme.txt':info.encode()}
    obj['SHA256SUMS.txt']=inventory(obj)
    return obj
def verify(folder,items,write=False):
    need(folder.resolve()==folder,'directory')
    if write:folder.mkdir(parents=True,exist_ok=True)
    need({p.name for p in folder.iterdir()}<=set(items),'extra file')
    for k,v in items.items():
        p=folder/k
        if write and not p.exists():
            with p.open('xb')as f:f.write(v)
        need(grab(p)==v,'mismatch '+k)
def release(period,action):
    need(period in ('a','b')and action in ('stage','publish','verify'),'arguments')
    name='First'if period=='a'else'Both'
    obj=compose(period)
    verify(D/name,obj,action=='stage')
    if action!='stage':verify(ROOT/name,obj,action=='publish')
    print(name,action,sha(obj['Deferrals.json']),sha(obj['Deferrals-kit.zip']))
if __name__=='__main__':release(*sys.argv[1:])
