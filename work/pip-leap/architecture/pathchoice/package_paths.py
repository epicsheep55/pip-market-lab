"""Assemble the offline report and a Python-only reproducibility kit."""
from constraint import *
import base64,io,tempfile,subprocess,zipfile
BASE=HERE.parents[2]/'pip-marks/dashboard/web'
OUT=HERE.parents[3]/'outputs/Pip-Leap/Paths'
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
    with tempfile.TemporaryDirectory(prefix='paths-')as td:
        out=Path(td).resolve()
        with zipfile.ZipFile(io.BytesIO(buf))as z:
            require(z.testzip()is None and len(set(z.namelist()))==len(z.namelist())<65)
            for file in z.infolist():
                n=file.filename
                require(Path(n).name==n and not n.startswith('.')and file.file_size<2500000,'kit structure')
                with (out/n).open('xb')as f:f.write(z.read(file))
        cmd=[sys.executable,'-B','-X','utf8','verify_paths.py']
        result=subprocess.run(cmd,cwd=out,capture_output=True,text=True,encoding='utf-8',timeout=40)
        require(result.returncode==0 and 'Verified'in result.stdout,result.stderr[-540:])
        return result.stdout.splitlines()[0]
def collect(doc):
    through=doc['last']
    items={n:data(resolve(n)) for n in constants()['files']}
    for p in (PLAN,HERE/'Readme.md',HERE/'verify_paths.py',DEPTH/'normalized'/'2a.json'):
        items[p.name]=data(p)
    for n in SERIES:
        if n<=through:
            for p in (path_for(str(n)+'a'),path_for(str(n)+'b'),first(n),last(n)):items[p.name]=data(p)
    items['Paths.json']=value(doc)
    items['SHA256SUMS.txt']=manifest(items)
    return items
def present(doc):
    template=data(HERE/'index.html').decode()
    css=(data(HERE.parent/'weekly/reader.css')+b'\n'+data(HERE/'paths.css')).decode()
    css=css.replace('__FONT__',base64.b64encode(data(BASE/'manrope.woff2')).decode())
    for key,val in [('__STYLE__',css),('__DATA__',value(doc).decode().replace('<','\\u003c')),
                    ('__JS__',data(HERE/'paths.js').decode())]:
        require(template.count(key)==1,'template')
        template=template.replace(key,val)
    require('fetch('not in template and '<script src'not in template and 'connect-src \'none\''in template,'network')
    return template.encode()
def content(end,pin):
    doc=enrich(synthetic()if end==0 else report(end,pin))
    g={f:data(HERE/f)for f in ('Limit.md','Plan.md','Readme.md')}|{'Paths.json':value(doc),
        'Paths.html':present(doc),'Manrope-license.txt':data(BASE/'manrope-LICENSE.txt')}
    if end:g['Path-kit.zip']=pack(collect(doc))
    g['SHA256SUMS.txt']=manifest(g)
    return g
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
    require(mode=='stage'or end==9,'no early publication')
    folder=HERE/('run-'+str(end))
    items=content(end,pin)
    if mode=='stage':write(folder,items)
    check(folder,items)
    if mode=='publish':write(OUT,items)
    if mode!='stage':check(OUT,items)
    note=validate(items['Path-kit.zip'])if end else 'synthetic'
    print(mode,end,note,hashb(items['Paths.json']),hashb(items['SHA256SUMS.txt']))
if __name__=='__main__':execute(sys.argv[1],int(sys.argv[2]),sys.argv[3])
