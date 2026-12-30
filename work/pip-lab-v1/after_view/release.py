"""Build a dated, static research page from pinned aggregate releases. Python 3.12 -I -B -S."""
import sys,json,re,time,hashlib,base64
from pathlib import Path
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
OUT=LAB.parents[1]/'outputs'/'Pip-Day'
CHECK='teams/approval_path_check/'
PLAN='approval_path/'
FONT='8c2def024c1bf31aacf3624ae3c4d701269b4ec3dc765c04830839f0d36b2d9e'
COPY='638bcd49dc65d44e9b7c427147ace7929dce7f1b51ea36c841c00c1fd500df21'
DIGESTS={'verify.py':'8b7474c0ce806d714d8ecd9028fc576a3f621ef5aba3d40734c4f5c95c952bdd',
         'counts.py':'d9ac4fe02dbe49449683cf7afdbd555ce08c882f5733180e6f7b0fd502722202'}
FAKE={'test_releases.py':'a67dcf1508abc092c056806e971f280d9ccfd89ab51f66ce6e9db7fb3672057f',
      'examples.py':'fb8516f87670be97ef98af82ece3bd0ee0f32165cf5a98b60d6a5247ffe34a44',
      'oracle.py':'16639f42af58fbd52f668948745a99d07830bfddde85b59c7aeb30ad7ff3c0db'}
REVIEW='c1e8caaa0dad0b69008bec0c6929dee4f6c9ffa6130855126ad2624adc771b5a'
def need(ok,why='unexpected item'):
    if not ok:raise ValueError(why)
def sha(data):return hashlib.sha256(data).hexdigest()
def read(p,expected=None):
    need(p==p.resolve()and p.is_file()and not p.is_symlink()and 0<p.stat().st_size<2000000)
    raw=p.read_bytes()
    need(expected is None or sha(raw)==expected,'version changed')
    return raw
def write(p,raw):
    need(p.resolve()==p and p.parent.resolve()==p.parent)
    if not p.exists():
        with p.open('xb')as f:f.write(raw)
    need(read(p)==raw,'name already used')
def review():
    for k,p in DIGESTS.items():read(LAB/CHECK/k,p)
    sys.path.insert(0,str(LAB/CHECK))
    import verify as c
    need(Path(c.__file__)==LAB/CHECK/'verify.py'and Path(sys.modules['counts'].__file__)==LAB/CHECK/'counts.py')
    c.verify_design()
    return c
def load(mode,n,pins):
    need(n in (0,3,6))
    c=review();links=[]
    if mode=='published':
        need(len(pins)==1+(n>0)and all(re.fullmatch('[0-9a-f]{64}',p)for p in pins))
        def link(label,name,pin=None):
            raw=read(LAB/name,pin)
            links.append(dict(label=label,path=name,sha=sha(raw)))
            return raw
        def source(name,pin,label):
            proved=c.verify_release(name,pin,c.load,time.time())
            proved.update(checks=DIGESTS)
            obj=c.document(link(label,PLAN+name,pin),pin)
            proof=link(label+' verification',CHECK+'Checked-'+name)
            need(c.encode(proved)==proof,'unverified release')
            return obj
        link('Study and definitions',PLAN+'Plan.md')
        link('Frozen study design',PLAN+'Design.json',c.PIN)
        link('Independent verification method',CHECK+'README.md',REVIEW)
        discovery=source('Block-0.json',pins[0],'Discovery')
        fresh=None
        if n:
            fresh=source('Summary-%d.json'%n,pins[1],'New periods combined')
            for i,p in enumerate(fresh['parts'],1):
                if p is not None:source('Block-%d.json'%i,p,'Period %d'%i)
    else:
        need(not pins and mode in ('mixed','empty','missing','complete'))
        for k,p in FAKE.items():read(LAB/CHECK/k,p)
        import test_releases as demo
        tmp={}
        def fixture(i):
            sample=demo.independent({} if mode=='empty'else demo.many())
            result=demo.block(i,sample)
            tmp[f'Block-{i}.json']=c.encode(result)
            return result
        discovery=fixture(0)
        c.verify_release('Block-0.json',sha(tmp['Block-0.json']),tmp.get,demo.READY)
        fresh=None
        if n:
            missing=list(range(1,n+1)) if mode=='missing'else [2]if mode=='mixed'else []
            results=[fixture(j)['result']for j in range(1,n+1)if j not in missing]
            fresh=dict(pin=c.PIN,count=n,missing=missing,total=c.combine(results),
                       parts=[None if j in missing else sha(tmp[f'Block-{j}.json'])for j in range(1,n+1)])
            name=f'Summary-{n}.json';tmp[name]=c.encode(fresh)
            c.verify_release(name,sha(tmp[name]),tmp.get,demo.READY)
    return dict(mode=mode,n=n,links=links,discovery=discovery,fresh=fresh)
def render(data):
    base=LAB.parent/'pip-marks/dashboard/web'
    def text(name):return read(HERE/name).decode('utf8')
    doc=text('page.html')
    payload=json.dumps(data,sort_keys=True,ensure_ascii=True,separators=(',',':'),allow_nan=False).replace('<','\\u003c')
    for k,v in [('STYLE',text('page.css')),('FONT',base64.b64encode(read(base/'manrope.woff2',FONT)).decode()),
                ('DATA',payload),('JS',text('page.js'))]:
        tag='@@'+k+'@@'
        need(doc.count(tag)==1,tag)
        doc=doc.replace(tag,v)
    need('@@'not in doc and 'http://'not in doc and 'https://'not in doc)
    return doc.encode()
def run(args):
    need(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    action,mode,num,*pins=args
    n=int(num)
    need(action in ('stage','publish','check')and(action=='stage'or mode=='published'))
    expected=pins.pop()if action!='stage'else None
    data=load(mode,n,pins)
    doc=render(data);pin=sha(doc)
    file={0:'Discovery.html',3:'FirstApprovals.html',6:'Approvals.html'}[n] if mode=='published'else'Fixture.html'
    folder=HERE/('proof-'+pin[:12])
    name='manrope-LICENSE.txt'
    note=read(LAB.parent/'pip-marks/dashboard/web'/name,COPY)
    if action=='stage':
        need(folder.resolve()==folder)
        folder.mkdir(exist_ok=True)
        write(folder/name,note);write(folder/file,doc)
    else:
        need(pin==expected and read(folder/name)==note and read(folder/file)==doc)
        need(OUT==OUT.resolve()and OUT.parent.is_dir())
        if action=='publish':
            OUT.mkdir(exist_ok=True)
            write(OUT/name,note);write(OUT/file,doc)
        need(read(OUT/name)==note and read(OUT/file)==doc)
    print(action,pin,file,mode,n)
if __name__=='__main__':run(sys.argv[1:])
