"""Only display offline packages that match the frozen rules and the published file."""
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
from io import BytesIO
import json,subprocess,sys
BASE=Path(__file__).resolve().parents[1]/'coverage'
def need(x):
    if not x:raise ValueError('Research package changed')
def sha(b):return sha256(b).hexdigest()
def file(f):
    need(f.resolve()==f and f.is_file()and f.stat().st_size<=2_000_000)
    return f.read_bytes()
def verified(site,stamp):
    found=[j for j in range(4)if (site/f'Checks-{j}.zip').is_file()]
    if not found:return None
    j=found[-1]
    core=BASE/'releases'/str(j)
    package=f'Checks-{j}.zip'
    buf=file(site/package)
    need(file(core/'Checks.zip')==buf)
    b=file(core/'Results.json')
    with ZipFile(BytesIO(buf))as z:
        need(len(z.infolist())<=18 and sum(a.file_size for a in z.infolist())<=1000000 and z.read('Results.json')==b)
    obj=json.loads(b)
    need(len(obj['blocks'])==j+1 and obj['as_of']<=stamp)
    lock=','.join(v or 'x'for v in obj['evidence'])
    need(len(lock)<280 and set(lock)<=set('x,0123456789abcdef'))
    v=subprocess.run([sys.executable,'-B','-E','-s','-X','utf8','package_report.py','verify',lock],cwd=BASE,capture_output=True,timeout=30)
    need(v.returncode==0 and v.stdout.decode('utf8').strip().endswith(f'verify {j} {sha(b)} {sha(buf)}'))
    return dict(index=j,checks=package,fingerprint=sha(buf),asof=obj['as_of'],blocks=obj['blocks'])
