"""Assemble the offline report and a Python-only reproducibility kit."""
from verify_ranges import *
HERE=D
DEPTH=D.parent/'depth'
SAVE=D/'checked'
RAW=D/'records'
SERIES=(1,2)
data=read
value=make
require=need
def hashb(b):return sha256(b).hexdigest()
import base64,io,tempfile,subprocess,zipfile
BASE=HERE.parents[2]/'pip-marks/dashboard/web'
OUT=HERE.parents[3]/'outputs/Pip-Leap/Ranges'
def manifest(g):
    return ''.join(hashb(v)+'  '+n+'\n'for n,v in sorted(g.items())).encode()
def pack(g):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w')as z:
        for n,v in sorted(g.items()):
            require(not n.startswith('.')and Path(n).name==n,'unsafe path')
            zi=zipfile.ZipInfo(n,date_time=(2026,12,27,0,0,0));zi.create_system=3;zi.external_attr=0o100644<<16
            z.writestr(zi,v,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    return buf.getvalue()
def validate(buf):
    with tempfile.TemporaryDirectory(prefix='ranges-')as td:
        out=Path(td).resolve()
        with zipfile.ZipFile(io.BytesIO(buf))as z:
            require(z.testzip()is None and len(set(z.namelist()))==len(z.namelist())<65)
            for file in z.infolist():
                n=file.filename
                require(Path(n).name==n and not n.startswith('.')and file.file_size<2500000,'kit structure')
                with (out/n).open('xb')as f:f.write(z.read(file))
        cmd=[sys.executable,'-B','-X','utf8','verify_ranges.py']
        result=subprocess.run(cmd,cwd=out,capture_output=True,text=True,encoding='utf-8',timeout=40)
        require(result.returncode==0 and 'Verified'in result.stdout,result.stderr[-540:])
        return result.stdout.splitlines()[0]
def fixed():
    return ({f:read(DEPTH/f) for f in PUBLIC}|
            {f:read(D/f)for f in PRICE+REPORT if f not in ('Query.json','Ranges.json')})
def collect(n,pin):
    need(n in (1,2))
    query=read(D/'Query.json');need(hashb(query)==pin,'selection lock')
    files=fixed()|{'Query.json':query}
    files['Ranges.json']=read(SAVE/f'Results-{n}.json')
    z=wire.decode(files['Ranges.json'])
    need(z['through']==n and z['query']==pin)
    for k in HISTORY:
        files['previous-'+k+'.json']=read(DEPTH/'normalized'/(k+'.json'))
    for k in SLOTS[:n*2]:
        files['view-'+k+'.json']=read(SAVE/(k+'.json'))
        for e in ('.json','.raw','.start'):
            p=RAW/(k+e)
            if p.is_file():files['record-'+k+e]=read(p)
    files['SHA256SUMS.txt']=manifest(files)
    return files
def badges(state):
    return dict(clock=state['clock'],why=state.get('reason'),bank=state['bank'],
        pools=sum(p['ok']for p in state['pools'].values()),
        arrays=3*sum(p.get('label')=='checked'for p in state['books'].values()))
def fixture():
    from test_compare import examples,bank,lose
    a,b=examples();c,d=(bank('2'+s)for s in 'ab')
    for ref in (c,d):ref['pools']['WSOL-USDC']['liquidity']=10**12
    readings=dict(zip(SLOTS,(a,b,c,d)))
    for k,t in wire.decode(read(D/'Protocol.json'))['targets'].items():readings[k]['clock']=t+1
    windows=[compare.review(a,b),compare.review(c,d)]
    totals=compare.aggregate([r for z in windows for r in z['rows']])
    report=dict(version=1,query='fixture',through=2,windows=windows,counts=totals,sources={})
    return report,{k:badges(f)for k,f in readings.items()}
def content(end,pin):
    files={f:read(D/f)for f in ('Flat.md','Plan.md')}
    if end:
        kit=collect(end,pin)
        files['Range-kit.zip']=pack(kit)
        page=wire.decode(kit['Ranges.json'])
        meta={k:badges(wire.decode(kit['view-'+k+'.json']))for k in SLOTS[:2*end]}
    else:
        page,meta=fixture()
    files['Manrope-license.txt']=read(BASE/'manrope-LICENSE.txt')
    files.update({'Ranges.html':present(dict(report=page,frames=meta,links=trace(page))),'Ranges.json':make(page)})
    files['SHA256SUMS.txt']=manifest(files)
    return files
def present(doc):
    template=data(HERE/'range.html').decode()
    css=(data(HERE.parent/'weekly/reader.css')+b'\n'+data(HERE/'range.css')).decode()
    css=css.replace('__FONT__',base64.b64encode(data(BASE/'manrope.woff2')).decode())
    for key,val in [('__STYLE__',css),('__DATA__',value(doc).decode().replace('<','\\u003c')),
                    ('__JS__',data(HERE/'range.js').decode())]:
        require(template.count(key)==1,'template')
        template=template.replace(key,val)
    require('fetch('not in template and '<script src'not in template and 'connect-src \'none\''in template,'network')
    return template.encode()
def check(folder,g):
    require(folder==folder.resolve() and set(p.name for p in folder.iterdir())==set(g),'file listing')
    for k,b in g.items():require(data(folder/k)==b,'changed '+k)
def write(folder,g):
    require(folder==folder.resolve(),'path')
    folder.mkdir(parents=True,exist_ok=True)
    for k,b in g.items():
        p=folder/k
        if p.exists():require(data(p)==b,'prior output '+k)
        else:
            with p.open('xb')as f:f.write(b)
def execute(mode,end,pin):
    require(mode in ('stage','publish','verify')and(end==0 or end in SERIES),'command')
    require(mode=='stage'or end==2,'no early publication')
    folder=HERE/('demo-'+str(end))
    items=content(end,pin)
    if mode=='stage':write(folder,items)
    check(folder,items)
    if mode=='publish':write(OUT,items)
    if mode!='stage':check(OUT,items)
    note=validate(items['Range-kit.zip'])if end else 'synthetic'
    print(mode,end,note,hashb(items['Ranges.json']),hashb(items['SHA256SUMS.txt']))
if __name__=='__main__':execute(sys.argv[1],int(sys.argv[2]),sys.argv[3])
