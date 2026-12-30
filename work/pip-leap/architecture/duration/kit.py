"""Portable duration verification using only the released public spot study."""
from replay_time import *
import zipfile,tempfile,subprocess,base64,html
APP=ROOT.parents[2]/'pip-marks/dashboard/web'
STAGE=ROOT/'preview'
OUT=ROOT.parents[3]/'outputs/Pip-Leap/Duration'
REF=OUT.parent/'Comparison'

def digest(b):return hashlib.sha256(b).hexdigest()
def manifest(parts):
    return ''.join(digest(v)+'  '+k+'\n'for k,v in sorted(parts.items())).encode()
def zip_bytes(parts):
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w')as db:
        for k,v in sorted(parts.items()):
            require(k and not Path(k).is_absolute() and '..' not in Path(k).parts and ':'not in k,'archive key')
            row=zipfile.ZipInfo(k,(2026,12,27,0,0,0))
            row.compress_type=zipfile.ZIP_DEFLATED
            db.writestr(row,v)
    return stream.getvalue()
def original_kit(doc):
    # Do not expose a source packet unless it was already approved for the public comparison reader.
    src=REF/'Vote-kit.zip'
    checks=read(REF/'SHA256SUMS.txt').decode().splitlines()
    require(sha(src)+'  Vote-kit.zip' in checks,'public kit manifest')
    content={}
    with zipfile.ZipFile(src)as z:
        require(z.testzip()is None and len(set(z.namelist()))==len(z.namelist()),'reference archive')
        for name in ['sample.py','compare.py','Design.md','seal.json','test_compare.py','statistics_check.py']:
            b=z.read(name);require(read(C/name)==b,'code integrity')
            content['comparison/'+name]=b
        for name,h in doc['receipts'].items():
            require(Path(name).name==name and name.endswith('.json.gz'),'source path')
            p='observations/'+name
            b=z.read(p)
            require(digest(b)==h,'public snapshot')
            content['comparison/'+p]=b
    return content
def kit(doc,front):
    files=dict(front)
    for k in ('test_time.py','compare_time.py','stress.py','Example.json','Arithmetic.json','plan.json','Protocol.md','replay_time.py'):
        files['architecture/duration/'+k]=read(ROOT/k)
    for k,v in original_kit(doc).items():files['architecture/'+k]=v
    files['Readme.txt']=b"""Extract the entire folder. Run the following commands at the top of the extracted folder using Python 3.11 or newer with the httpx library already available.

python -B architecture/duration/replay_time.py
python -B architecture/duration/stress.py

The verification uses local files only. The original collector imports httpx. The verifier reads its sealed output without starting the collector or making requests. It checks 73 released public observations, 279 possible team decisions, all three price windows, the equal-weight summaries, the exports, the synthetic example and the nine tests. The second command checks 50 extra generated calendars.

Leaders.csv includes all nine teams for each of 31 starts. Starts.csv reports equal weights only on fully priced start groups, one set of 31 per cost assumption. The allowance is applied once, to the final hypothetical proceeds at each horizon. Unavailable values are blank. An individual difference can be calculated even when a missing third price bars the group from the matched comparison. Full precision values in Findings.json use fraction strings. Signal numbers in the reader and start field are one-based. File numbers in the original comparison are zero-based.

No changes to the wallet, trade settings, scanner or voting rules are required.
"""
    files['Checksums.txt']=manifest(files)
    return zip_bytes(files)
def verify_zip(b):
    with tempfile.TemporaryDirectory() as t:
        base=Path(t).resolve()
        with zipfile.ZipFile(io.BytesIO(b))as z:
            require(z.testzip()is None and len(z.namelist())==len(set(z.namelist())),'archive proof')
            for k in z.namelist():
                p=base/k
                require(p.resolve()==p and p.is_relative_to(base),'kit path')
                p.parent.mkdir(exist_ok=True,parents=True)
                with p.open('xb')as s:s.write(z.read(k))
        r=subprocess.run([sys.executable,'-B','-X','utf8','architecture/duration/replay_time.py'],
           cwd=t,capture_output=True,text=True,timeout=240)
        require(r.returncode==0 and 'Ran 9 tests'in r.stderr and '73 original' in r.stdout and 'Verified 279' in r.stdout,r.stderr[-800:])
