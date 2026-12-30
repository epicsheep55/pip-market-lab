"""Make a read-only offline review package. Keep public aggregate evidence only."""
from validate_overlap import *
import zipfile,io,os,sys,tempfile,subprocess
dest=HERE.parents[3]/'outputs/Pip-Leap/Joint'
def build():
    proof=prove()
    check(proof['pin']==PIN)
    files={k:readfile(HERE/k)for k in ('joined.py','validate_overlap.py','collect_join.py','test_joint.py','Plan.md','Readme.md','Join.json')}
    files['support-b.json']=readfile(HERE.parent/'route_review/support-b.json')
    files['SHA256SUMS.txt']=''.join(f'{sha256(v).hexdigest()}  {n}\n' for n,v in sorted(files.items())).encode()
    data=io.BytesIO()
    with zipfile.ZipFile(data,'w')as z:
        for n,v in sorted(files.items()):
            info=zipfile.ZipInfo(n,(2026,12,27,15,10,0));info.external_attr=0o644<<16
            z.writestr(info,v,compress_type=zipfile.ZIP_DEFLATED)
    return files,data.getvalue()
def provezip(raw,files):
    with tempfile.TemporaryDirectory()as td,zipfile.ZipFile(io.BytesIO(raw))as z:
        check(set(z.namelist())==set(files)and len(z.namelist())==len(files)and z.testzip()is None)
        for k,b in files.items():
            check(Path(k).name==k and z.read(k)==b)
            (Path(td)/k).write_bytes(b)
        for args in (['validate_overlap.py'],['-m','unittest','test_joint']):
            r=subprocess.run([sys.executable,'-B',*args],cwd=td,capture_output=True,timeout=30)
            check(r.returncode==0)
def main(mode):
    check(mode in ('check','publish','verify'))
    files,raw=build()
    provezip(raw,files)
    out={k:files[k] for k in ('Readme.md','Plan.md','Join.json')}
    out['Joint.zip']=raw
    out['SHA256SUMS.txt']=''.join(f'{sha256(v).hexdigest()}  {n}\n' for n,v in sorted(out.items())).encode()
    if mode!='check':
        check(dest.resolve()==dest)
        if mode=='publish':dest.mkdir(exist_ok=True)
        for k,v in out.items():
            p=dest/k
            check(p.resolve()==p)
            if not p.exists()and mode=='publish':
                with p.open('xb')as f:f.write(v)
            check(readfile(p)==v)
    print(mode,len(files),sha256(raw).hexdigest(),len(raw))
if __name__=='__main__':main(sys.argv[1])
