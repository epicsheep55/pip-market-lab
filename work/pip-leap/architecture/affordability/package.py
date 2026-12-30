"""Create the local entry-cost reader, with a reproducible offline audit."""
from cost_replay import *
import base64,zipfile,subprocess,tempfile
import overview
from test_afford import example
OUT=ROOT.parents[3]/'outputs/Pip-Leap/Entry'
read=produce.read

def chart(data,sample=False):
    info=dict(data)
    due=verify()
    openings=[]
    for s in data['openings']:
        def israel(side):
            key=str(s['index'])+side
            return datetime.datetime.fromtimestamp(due[key],datetime.timezone(datetime.timedelta(hours=2))).strftime('%H:%M')
        openings.append(s|dict(local=israel('a'),close=israel('b')))
    info['openings']=openings
    html=read(ROOT/'cost.html').decode()
    css=read(ROOT.parent/'weekly'/'reader.css').decode()+'\n'+read(ROOT/'cost.css').decode()
    font=base64.b64encode(read(overview.APP/'manrope.woff2')).decode()
    mode='Offline fixture' if sample else ('Public prices · No orders' if data['through']==9 else 'Early reading · No orders')
    links='' if sample else '<a href="Openings.csv">Openings ↓</a><a href="Sales.csv">Sales ↓</a><a href="Test.md">Method</a><a href="Entry-kit.zip">Evidence ↓</a>'
    items=[('MODE',mode),('CSS',css.replace('__FONT__',font)),('CODE',read(ROOT/'cost.js').decode()),
           ('DATA',compact(info).decode().replace('<','\\u003c')),('LINKS',links)]
    for tag,value in items:
        f='__'+tag+'__';require(html.count(f)==1,'template '+tag)
        html=html.replace(f,value)
    if sample:html=html.replace('<h1>','<h1>FIXTURE · ')
    require(not any(h in html for h in ('https:','http:','fetch(','XMLHttpRequest','WebSocket(')),'external calls')
    return html.encode()

def kit(n,site):
    site=dict(site)
    source=overview.kit(n,{})
    with zipfile.ZipFile(io.BytesIO(source))as lib:
        require(not lib.testzip(),'input archive')
        for k in lib.namelist():
            if k.startswith(('architecture/','engineering/'))and not k.endswith('/replay.py'):
                site[k]=lib.read(k)
    for f in ('balance.py','amounts.py','Protocol.json','Arithmetic.json','Test.md','test_afford.py','cost_replay.py'):
        site['architecture/affordability/'+f]=read(ROOT/f)
    site['Readme.txt']=b"""Entry costs on Solana

Extract the folder, then from its root run this command with Python 3.11 or newer.

python -B architecture/affordability/cost_replay.py

The offline code reproduces the exact tables, their recorded source states and 13 arithmetic tests. It compares the unadjusted orders against the independently checked Depth formula. Missing observations remain missing. A match confirms reproducibility. It cannot establish that a live route or wallet was available.

A micro is one millionth of one USDC, priced at dollar parity. Each target coin has six decimals. SOL has one billion lamports. A maximum below zero means even modeled fixed charges would exceed the allowance. Blank entries mean unavailable. The original comparison lot is included even when the unadjusted spend would not fit. Only the 'principal_micros' column specifies the example actually used for the net calculation.

Prices and charges in the CSV exports are rounded to 12 places. Cost.json has exact fractions. See Test.md, the two lock files and the underlying Depth method. An opening spot is valid only on a supported, guarded public reference pool. Each exit uses its own spot to convert the assumed network charge. Unsupported prices are not extrapolated. Outcomes are hypothetical. No order or wallet functions are included.
"""
    site['Checksums.txt']=overview.checksums(site)
    return overview.archive(site)

def check_zip(b):
    with tempfile.TemporaryDirectory()as t:
        root=Path(t).resolve()
        with zipfile.ZipFile(io.BytesIO(b))as z:
            require(not z.testzip()and len(z.namelist())==len(set(z.namelist())),'kit')
            for k in z.namelist():
                file=root/k
                require(file==file.resolve() and file.is_relative_to(root) and ':' not in k,'bad path')
                file.parent.mkdir(exist_ok=True,parents=True)
                with file.open('xb')as f:f.write(z.read(k))
        r=subprocess.run([sys.executable,'-B','-X','utf8','architecture/affordability/cost_replay.py'],
            cwd=t,capture_output=True,text=True,timeout=60)
        require(r.returncode==0 and 'Replayed'in r.stdout and 'Ran 13 tests'in r.stderr,r.stderr[-800:])

def build(mode,n):
    require(mode in ('preview','publish','verify')and(mode=='preview'or n==9),'mode')
    x=capture(n)
    basic=tables(x)|{'Entry.html':chart(x),'Cost.json':compact(x),'Test.md':read(ROOT/'Test.md'),
           'Protocol.json':read(ROOT/'Protocol.json'),'Arithmetic.json':read(ROOT/'Arithmetic.json'),
           'Depth.md':read(D/'Depth.md'),'Manrope-license.txt':read(overview.APP/'manrope-LICENSE.txt')}
    basic['Entry-kit.zip']=kit(n,basic)
    basic['SHA256SUMS.txt']=overview.checksums(basic)
    check_zip(basic['Entry-kit.zip'])
    stage=ROOT/('run-'+str(n))
    overview.write(stage,basic,'preview'if mode=='preview' else 'verify')
    if mode!='preview':overview.write(OUT,basic,mode)
    print(mode,n,len(x['rows']),overview.digest(basic['Cost.json']),overview.digest(basic['Entry-kit.zip']))
    for k,c in x['coverage'].items():
        print(k,c['observed'],c['fits'],c['cut'],c['below'],*[c[s]['priced']for s in ('direct','bridge')])

def fixtures():
    code_check()
    for j,(n,kind) in enumerate(((9,'full'),(9,'mixed'),(9,'empty'),(2,'full'),(2,'low'))):
        frames,certs=example(n,kind)
        o=[];rows=[]
        for i,c in certs.items():
            a,b=[frames[str(i)+x]for x in 'ab']
            if kind=='low':
                from check_examples import pool
                a['pools']['WSOL-USDC']=pool('WSOL-USDC',7212,liquidity=10**15)
                c=interior.compare_paths(a,b,None)|dict(index=i)
            stamp,group=pair(a,b,c)
            o.append(stamp);rows.extend(group)
        x=dict(through=n,openings=o,rows=rows,limit=CEILING,minimum=MINIMUM,original=ORIGINAL,
               fixed={k:terms(ANCHOR,v)for k,v in SETUPS.items()})
        x['coverage']=summary(x)
        overview.write(ROOT/('fixture'+str(j)),{'Entry.html':chart(x,True),'Cost.json':compact(x)},'fixture')
        print(j,kind,len(x['rows']))
if __name__=='__main__':
    if sys.argv[1:]==['test']:fixtures()
    else:build(sys.argv[1],int(sys.argv[2]))
