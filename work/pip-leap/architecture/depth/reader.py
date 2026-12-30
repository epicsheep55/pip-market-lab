"""Build a standalone public-depth reader. Checked data and illustrative fixtures remain separate."""
from price_summary import *
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from tempfile import TemporaryDirectory
import base64,subprocess
WEB=D.parents[2]/'pip-marks/dashboard/web'
TARGET=D.parents[3]/'outputs/Pip-Leap/Depth'
def grab(p):
    verify.digest(p)
    return p.read_bytes()
def sha(x):return hashlib.sha256(x).hexdigest()
def encode(d):return (json.dumps(d,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def site(data,demo=False):
    payload=encode(data)
    page=grab(D/'depth.html').decode()
    if demo:
        page=page.replace('Public data · No orders','QA fixture · Simulated').replace('27 Dec 2026','Fixture')
        page=page.replace('<h1>','<h1>TEST ONLY · ')
    theme=grab(D.parent/'weekly/reader.css')+b'\n'+grab(D/'depth.css')
    for tag,text in [('CSS',theme.decode()),('FONT',base64.b64encode(grab(WEB/'manrope.woff2')).decode()),
                     ('SCRIPT',grab(D/'depth.js').decode()),('DATA',payload.decode().replace('<','\\u003c'))]:
        marker='__'+tag+'__';check(page.count(marker)==1)
        page=page.replace(marker,text)
    check(all(k not in page for k in ('https:','http:','fetch(','XMLHttpRequest','WebSocket(')))
    return {'Depth.html':page.encode(),'Cases.csv':csvbytes(data),'Summary.json':payload,
        'Method.md':grab(D/'Depth.md'),'Manrope-license.txt':grab(WEB/'manrope-LICENSE.txt')}
def zipdata(files):
    target=io.BytesIO()
    with ZipFile(target,'w',compression=ZIP_DEFLATED)as stream:
        for name,body in sorted(files.items()):
            part=ZipInfo(name,date_time=(2026,12,27,0,0,0))
            part.compress_type=ZIP_DEFLATED
            stream.writestr(part,body)
    return target.getvalue()
def sums(files):return ''.join(f'{sha(b)}  {f}\n'for f,b in sorted(files.items())).encode()

KITCODE="""from price_summary import *
from check_examples import VerifyExamples
from wire_tests import BinaryReview
import wire
import unittest
if __name__=='__main__':
    copy=D.parents[1]
    for line in (copy/'SHA256SUMS.txt').read_text().splitlines():
        h,f=line.split('  ',1)
        z=copy/f
        check(z.resolve()==z and z.is_relative_to(copy)and '..' not in Path(f).parts and verify.digest(z)==h)
    a=loads(copy/'Summary.json')
    b=summary(a['n'])
    frames=[wire.cross(str(j)+side) for j in range(1,b['n']+1) for side in 'ab']
    check(frames==loads(copy/'Wire.json'))
    check(a==b and csvbytes(b)==(copy/'Cases.csv').read_bytes())
    print('Reproduced',b['n'],'pairs')
    unittest.main(verbosity=1)
"""
def sales(n):
    from extract import normalized,confirm
    confirm(verify.LOCK)
    for j in range(1,n+1):
        for tag in ('a','b'):normalized(str(j)+tag)
    data=summary(n)
    proof=verify.verify(n)
    check(proof==loads(D/'checked'/('pairs-%02d.json'%n)))
    basic=site(data)
    kit=dict(basic)
    for filename in ('interior.py','price_summary.py','formula-lock.json','capture-lock.json','reconcile.py','check_examples.py'):
        kit['architecture/depth/'+filename]=grab(D/filename)
    for j in range(1,n+1):
        for name in (f'normalized/{j}a.json',f'normalized/{j}b.json',f'scores/{j}.json'):
            kit['architecture/depth/'+name]=grab(D/name)
    kit['engineering/'+verify.E.name]=grab(verify.E)
    import wire
    frames=[]
    for f,h in {'wire.py':'df03148c90ce31851e78426f496a96857369a76bb03bb3aa61804b2549a9ebe9',
                'wire_tests.py':'0c9e3fee69989c4bbfd532c5e590ecea522626bdd51b9b4e5c829d952c3c7161',
                'public-identities.json':wire.MARKETS}.items():
        b=grab(D/f)
        check(sha(b)==h,'audit program')
        kit['architecture/depth/'+f]=b
    for j in range(1,n+1):
        for side in 'ab':
            name=str(j)+side
            frames.append(wire.cross(name))
            ticket='records/'+name+'.json'
            if (D/ticket).exists():
                kit['architecture/depth/'+ticket]=grab(D/ticket)
                for part,task in loads(D/ticket)['jobs'].items():
                    if task['status']!='ok':continue
                    check(part in ('market','deposit') and task['file']==name+'-'+part+'.raw')
                    dest='records/'+task['file']
                    kit['architecture/depth/'+dest]=grab(D/dest)
    kit['Wire.json']=encode(frames)
    kit['architecture/depth/replay.py']=KITCODE.encode()
    kit['Evidence.json']=encode(proof)
    kit['Reader.txt']=b"""Public price examples on Solana

Extract the complete archive, open a terminal in its top folder and run
python -B architecture/depth/replay.py

Python 3.11+ and the standard library are enough. No secret, network connection, wallet or trade privileges are needed. This reproduces the tables and checks the two separate arithmetic implementations on the normalized readings. Additional synthetic fixtures test what happens when observations are missing or modified.

One quote atom is one millionth of USDC. Every studied token other than wrapped SOL also uses six decimals. Wrapped SOL uses nine. Each example uses the whole modeled output at entry for both independent resale comparisons. Exact signs and paired measurements use integers and rational numbers. The table rounds for display.

Wire.json counts source checks. The archive contains successful public market and storage responses, recorded timestamps, the fixed pool and vault addresses, and a second implementation for reading the raw bytes. It checks the clock and slot, observed storage requirement, public identifiers, token quantities and 11 fields per usable pool against the normalized readings. Sources for omitted estimates stay outside those counts. Error bodies are excluded.

This is an offline check against the included public responses. It cannot authenticate a provider, prove a block or simulate trade instructions. The original capture checked on-chain address derivation separately. The offline reader checks the preselected addresses directly. The capture and formula records document the original study.

See Method.md for scope, schedule, assumptions and primary sources. Missing prices cannot be treated as profits, losses or trade approvals.
"""
    kit['SHA256SUMS.txt']=sums(kit)
    basic['Depth-kit.zip']=zipdata(kit)
    basic['SHA256SUMS.txt']=sums(basic)
    return basic
def secure(folder,assets):
    check(folder.resolve()==folder and {p.name for p in folder.iterdir()}==set(assets),'file list')
    for p,s in assets.items():check(grab(folder/p)==s,p)
def write(p,data,preview=False):
    check(p.resolve()==p)
    p.mkdir(parents=True,exist_ok=True)
    for f,b in data.items():
        loc=p/f
        check(loc.resolve()==loc and Path(f).name==f)
        if preview:loc.write_bytes(b)
        elif not loc.exists():
            with loc.open('xb')as dest:dest.write(b)
    secure(p,data)
def check_kit(p):
    with TemporaryDirectory()as tmp:
        root=Path(tmp).resolve()
        with ZipFile(p/'Depth-kit.zip')as z:
            check(z.testzip()is None and len(set(z.namelist()))==len(z.namelist()))
            for n in z.namelist():
                f=root/n
                check(f.resolve().is_relative_to(root) and not Path(n).is_absolute()and '..' not in Path(n).parts)
                f.parent.mkdir(parents=True,exist_ok=True)
                with f.open('xb')as g:g.write(z.read(n))

        result=subprocess.run([sys.executable,'-B','-X','utf8','architecture/depth/replay.py'],
                cwd=root,timeout=70,capture_output=True,text=True)
        check(result.returncode==0 and 'Reproduced' in result.stdout,result.stderr[-900:])
def test_data():
    from check_examples import fake
    for j,(mode,n)in enumerate([('whole',1),('some',9),('all missing',9)]):
        with TemporaryDirectory()as tmp:
            x=Path(tmp).resolve()
            fake(x,mode)
            (x/'capture-lock.json').write_bytes(grab(D/'capture-lock.json'))
            data=summary(n,x)
            write(D/('fixture'+str(j)),site(data,True),True)
            print('QA',j,n,data['verified'])
def job(action,n):
    check(action in ('preview','publish','verify')and 1<=n<=9)
    stage=D/('run-%02d'%n)
    check(n==9 or action=='preview')
    files=sales(n)
    if action=='preview':
        write(stage,files,True);check_kit(stage)
    else:
        secure(stage,files)
        if action=='publish':write(TARGET,files)
        secure(TARGET,files)
        if action=='verify':check_kit(TARGET)
    print(action,n,sha(files['Depth.html']),sha(files['Depth-kit.zip']))
if __name__=='__main__':
    if sys.argv[1:]==['fixtures']:test_data()
    else:job(sys.argv[1],int(sys.argv[2]))
