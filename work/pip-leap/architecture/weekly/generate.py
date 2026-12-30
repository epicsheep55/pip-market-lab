"""Create reproducible reader and offline replay. No secret, wallet or network dependencies."""
from replay import *
import base64,tempfile,subprocess,os
DEST=HERE.parents[3]/'outputs/Pip-Leap/Weekly'
STAGE=HERE/'stage'
WEB=HERE.parents[2]/'pip-marks/dashboard/web'
def read(q):
    check(q.resolve()==q)
    return q.read_bytes()
def sums(kit):return ''.join(f'{hashlib.sha256(b).hexdigest()}  {n}\n'for n,b in sorted(kit.items())).encode()
def encode(obj):return (json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def assets():
    d,table=make_data(*readall())
    page=read(HERE/'reader.html').decode()
    for slot,content in [('__STYLE__',read(HERE/'reader.css').decode()),
                          ('__FONT__',base64.b64encode(read(WEB/'manrope.woff2')).decode()),
                          ('__SCRIPT__',read(HERE/'reader.js').decode()),
                          ('__DATA__',encode(d).decode().replace('<','\\u003c'))]:
        check(page.count(slot)==1);page=page.replace(slot,content)
    check('https:' not in page and 'http:' not in page and 'fetch(' not in page)
    kit={f:read(HERE/f)for f in ['weekly.py','cross_check.py','diagnose.py','test_weekly.py','replay.py','weekly.json']}
    kit.update({f:read(D/f)for f in ['weekly_repeat.py','weekly_postcheck.py','Weekly-design.md','weekly-observations.json','weekly-results.json','weekly-sensitivity.json']})
    kit['Reader.json']=encode(d)
    kit['Weeks.csv']=table
    kit['README.txt']=b"""Extract this folder, then run Python 3.11+ offline.\n\npython -B replay.py\npython -B -m unittest test_weekly\n\nThe replay rebuilds the two panels from the included dated observations and checks them against an independent calculation. It also verifies the post-study counts with a separate algorithm. No live feeds are accessed.\n\nWeekly-design.md records the original study. weekly-observations.json contains the selected bars, source file list and content hashes. The full 216 public Binance archives are not bundled. The source scripts for the original calculations use their original project paths. Use replay.py for the portable check.\n\nAll money fields in Reader.json use millionths of a US dollar at assumed parity. Weeks.csv uses dollars. The scheduled hold baseline always runs to July 25, 2026. The separate diagnostic hold in weekly.json stops at the last priced weekly exit, July 11 for the ecosystem. Hold returns cover the whole interval. No executable routes or account returns are implied.\n"""
    kit['SHA256SUMS.txt']=sums(kit)
    bio=io.BytesIO()
    with zipfile.ZipFile(bio,'w')as z:
        for key,v in sorted(kit.items()):
            meta=zipfile.ZipInfo(key,(2026,12,26,22,0,0));meta.create_system=0
            z.writestr(meta,v,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    files={'Weekly.html':page.encode(),'Study.zip':bio.getvalue(),'Weeks.csv':table,'manrope-LICENSE.txt':read(WEB/'manrope-LICENSE.txt')}
    files['SHA256SUMS.txt']=sums(files)
    return files
def verify(directory,files):
    check(directory.resolve()==directory and {p.name for p in directory.iterdir()}==set(files))
    for n,f in files.items():check(read(directory/n)==f,n)
    with tempfile.TemporaryDirectory()as tmp,zipfile.ZipFile(directory/'Study.zip')as z:
        for p in z.namelist():
            check(Path(p).name==p and not p.startswith('.'))
            with (Path(tmp)/p).open('xb') as h:h.write(z.read(p))
        def run(cmd,ok=True):
            t=subprocess.run([sys.executable,'-B','-X','utf8',*cmd],cwd=tmp,capture_output=True,timeout=45)
            check((t.returncode==0)==ok,t.stderr.decode()[-320:])
        run(['replay.py']);run(['-m','unittest','test_weekly'])
        x=Path(tmp)/'weekly.json'
        x.write_bytes(x.read_bytes()+b' ');run(['replay.py'],False)
        with (Path(tmp)/'SHA256SUMS.txt').open('w')as h:
            h.write(sums({f.name:f.read_bytes()for f in Path(tmp).iterdir()if f.name!='SHA256SUMS.txt'}).decode())
        run(['replay.py'],False)
    print(directory.name,digest(directory/'Weekly.html'),len(files),'files checked with replay, unit and two rejection tests')
def stage(q,files):
    check(q.resolve()==q)
    q.mkdir(exist_ok=True)
    for n,v in files.items():
        f=q/n
        if f.exists()and q==DEST:check(read(f)==v)
        else:
            check(f.resolve()==f)
            with f.open('wb'if q==STAGE else 'xb')as stream:stream.write(v)
if __name__=='__main__':
    mode=sys.argv[1:];files=assets()
    if mode==['preview']:stage(STAGE,files);verify(STAGE,files)
    elif mode==['publish']:
        verify(STAGE,files);stage(DEST,files);verify(DEST,files)
    elif mode==['verify']:verify(DEST,files)
    else:raise SystemExit(1)
