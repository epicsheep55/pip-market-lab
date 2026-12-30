"""Pack the independent study as a stand-alone, local reader with a sealed replay."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json,zipfile,io,subprocess,csv,hashlib,base64,sys
from produce import read,check,doc,data,HERE,COINS,LABELS,STRUCTURE,review,build,floorcheck,sha,dump,D,reconcile
from test_holding import demo,primary
LOCK='d882f5a548e785c26db5da20a0292ee4e73ceb049beac2b708ca0a149eff7099'
APP=HERE.parents[2]/'pip-marks/dashboard/web'
OUT=HERE.parents[3]/'outputs/Pip-Leap/Holding'
def digest(b):
    return hashlib.sha256(b).hexdigest()
def csv_export(z):
    rows=[]
    for r in z['rows']:
        rows.append(dict(coin=r['asset'],holding=r['kind'],start=r['origin'],end=r['end'],
          planned_seconds=r['planned'],actual_seconds=r['elapsed'],usdc_in_micros=723662,
          acquired_atoms=r['entry'],atoms_per_token=10**(9 if r['asset']=='WSOL'else 6),resale_micros=r.get('sale'),
          purchase_fee_micros=r['buy_fee'],sale_pool_fee_atoms=r.get('sell_fee'),
          gross_1e11_usd=r.get('gross'),max_equal_fee_lamports=r.get('fee_room'),
          **{k+'_1e11_usd':r.get('net',{}).get(k)for k in STRUCTURE},omission=r.get('why')))
    f=io.StringIO()
    w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
    w.writeheader();w.writerows(rows)
    return f.getvalue().encode('utf-8-sig')
def page(z,test):
    html=read(HERE/'holding.html').decode()
    style=read(HERE.parent/'weekly/reader.css').decode()+'\n'+read(HERE/'holding.css').decode()
    style=style.replace('__FONT__',base64.b64encode(read(APP/'manrope.woff2')).decode())
    js=read(HERE/'holding.js').decode()
    links='<a href="Cases.csv">All examples ↓</a><a href="Study.md">Method</a><a href="Holding-kit.zip">Evidence ↓</a>'
    if test:html=html.replace('<h1>','<h1>FIXTURE · ')
    mode='Synthetic check' if test else ('Public prices · No orders' if z['prefix']==9 else 'Early data · No orders')
    for tag,txt in [('CSS',style),('MODE',mode),('CODE',js),('DATA',dump(z).decode().replace('<','\\u003c')),('DOWNLOADS',''if test else links)]:
        token='__'+tag+'__';check(html.count(token)==1,'placeholder')
        html=html.replace(token,txt)
    check(not any(q in html for q in ('https:','http:','fetch(','WebSocket(','XMLHttpRequest')),'network')
    return html.encode()
def example(n,mode):
    f,t=demo(n,mode)
    rows=build(f,t,n)
    return dict(prefix=n,terms=STRUCTURE,proof=floorcheck(rows,primary(f,n)),rows=rows,aggregate=review(rows,n),
        clocks={l:dict(clock=x['clock'],bank=x['bank']) for l,x in f.items()},due={k:t[k]for k in f})
def checksums(parts):
    return ''.join(digest(b)+'  '+f+'\n'for f,b in sorted(parts.items())).encode()
def archive(parts):
    mem=io.BytesIO()
    with zipfile.ZipFile(mem,'w')as z:
        for name,b in sorted(parts.items()):
            check(not Path(name).is_absolute()and '..' not in Path(name).parts,'archive')
            entry=zipfile.ZipInfo(name,(2026,12,27,0,0,0))
            entry.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(entry,b)
    return mem.getvalue()
def kit(n,site):
    files=dict(site)
    for f in ('paths.py','produce.py','test_holding.py','code.json','protocol.json','Study.md'):
        files['architecture/holding/'+f]=read(HERE/f)
    for f in ('check_examples.py','public-identities.json','wire.py','interior.py','reconcile.py','capture-lock.json','formula-lock.json','Depth.md'):
        files['architecture/depth/'+f]=read(D/f)
    files['engineering/'+reconcile.E.name]=read(reconcile.E)
    for j in range(2,n+1):
        name='scores/'+str(j)+'.json'
        files['architecture/depth/'+name]=read(D/name)
        for x in 'ab':
            a=str(j)+x
            name='normalized/'+a+'.json'
            files['architecture/depth/'+name]=read(D/name)
            rec='records/'+a+'.json'
            if (D/rec).exists():
                files['architecture/depth/'+rec]=read(D/rec)
                for k,v in doc(D/rec)['jobs'].items():
                    check(k=='market','public pool readings only')
                    if v['status']=='ok':
                        body='records/'+a+'-market.raw'
                        files['architecture/depth/'+body]=read(D/body)
    part=read(HERE/'overview.py').decode().split('def csv_export(z):',1)[1].split('def page(z,test):',1)[0]
    files['architecture/holding/replay.py']=('''from produce import *
from test_holding import Arithmetic
import io,csv,unittest
def csv_export(z):'''+part+"""
if __name__=='__main__':
    folder=HERE.parents[1]
    for line in (folder/'Checksums.txt').read_text().splitlines():
        h,f=line.split('  ',1)
        p=folder/f
        check(p==p.resolve() and p.is_relative_to(folder) and sha(p)==h,'file checksum')
    z=doc(folder/'Summary.json')
    a=data(z['prefix'],z['lock'])
    check(dump(a)==read(folder/'Summary.json') and csv_export(a)==read(folder/'Cases.csv'),'replication')
    print('Checked',len(a['rows']),'price examples, including gaps')
    unittest.main()
""").encode()
    files['Readme.txt']=b"""Extract everything. From the top folder run this command with Python 3.11 or newer.

python -B architecture/holding/replay.py

The verifier is offline. It compares the locked arithmetic, recorded public bytes and normalized pool state, then reruns the exact-integer table, CSV and synthetic examples. This does not prove external data authenticity, account access, successful transaction execution or a forward return. No secret, personal address or wallet connection is required.

Amounts named 1e11_usd in Cases.csv are integers. Divide by 1000000000 to get US cents. A micro-USDC is one millionth of one USDC. Sale proceeds already account for both pool fees. The two network charges are separate and the deposit model treats a single hypothetical amount as unavailable. Empty values represent omissions or unavailable comparisons. The gain threshold for the two equal charges requires a strictly positive result.

The study uses direct public pools only. Holding windows are endpoint comparisons with no intermediate stop. The first included start is 2a on the original calendar. The prior missed 1a and 1b readings are excluded by design from this distinct question and remain missing in the parent study. See Study.md and Depth.md.
"""
    files['Checksums.txt']=checksums(files)
    return archive(files)
def verify_zip(data):
    with TemporaryDirectory()as t:
        base=Path(t).resolve()
        with zipfile.ZipFile(io.BytesIO(data))as z:
            check(not z.testzip() and len(z.namelist())==len(set(z.namelist())),'archive')
            for name in z.namelist():
                dest=base/name
                check(base==dest.resolve().parent or dest.resolve().is_relative_to(base),'path')
                dest.parent.mkdir(exist_ok=True,parents=True)
                with dest.open('xb')as g:g.write(z.read(name))
        r=subprocess.run([sys.executable,'-X','utf8','-B','architecture/holding/replay.py'],
            cwd=t,capture_output=True,timeout=55,text=True)
        check(r.returncode==0 and 'price examples' in r.stdout,r.stderr[-900:])
def write(folder,files,mode):
    check(folder.resolve()==folder,'dir')
    if mode!='verify':folder.mkdir(exist_ok=True)
    for k,v in files.items():
        f=folder/k
        check(Path(k).name==k and f.resolve()==f,'output')
        if mode=='fixture':f.write_bytes(v)
        elif mode!='verify'and not f.exists():
            with f.open('xb')as fp:fp.write(v)
        check(read(f)==v,'file changed '+k)
    check(set(x.name for x in folder.iterdir())==set(files),'unexpected files')
def build_report(mode,n):
    check(mode in ('preview','publish','verify')and (mode=='preview'or n==9),'mode')
    stage=HERE/f'read-{n}'
    z=data(n,LOCK)
    check(dump(z)==read(HERE/'certified'/f'result-{n}.json'),'certification')
    basic={'Summary.json':dump(z),'Holding.html':page(z,False),'Study.md':read(HERE/'Study.md'),'Depth.md':read(D/'Depth.md'),
       'Manrope-license.txt':read(APP/'manrope-LICENSE.txt'),'Cases.csv':csv_export(z)}
    basic['Holding-kit.zip']=kit(n,basic)
    basic['SHA256SUMS.txt']=checksums(basic)
    write(stage,basic,'preview'if mode=='preview'else 'verify')
    verify_zip(basic['Holding-kit.zip'])
    if mode!='preview':write(OUT,basic,mode)
    print(mode,n,len(z['rows']),digest(basic['Holding.html']),digest(basic['Holding-kit.zip']))
if __name__=='__main__':
    if sys.argv[1:]==['test']:
        for k,(n,design)in enumerate([(9,'full'),(9,'mixed'),(9,'empty'),(2,'full')]):
            model=example(n,design)
            write(HERE/('fixture'+str(k)),{'Summary.json':dump(model),'Holding.html':page(model,True)},'fixture')
            print(k,n,design,len(model['rows']))
    else:build_report(sys.argv[1],int(sys.argv[2]))
