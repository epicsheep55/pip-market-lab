"""Read-only, offline rerun of a known set of research files. Use Python 3.12."""
from pathlib import Path
import sys,hashlib,re
root=Path(__file__).resolve().parent
def check(cond,err='Unexpected file'):
    if not cond:raise ValueError(err)
if __name__=='__main__':
    sys.dont_write_bytecode=True
    check(sys.version_info[:2]==(3,12),'Use Python 3.12 for this comparison')
    seen=set()
    for line in (root/'SHA256SUMS').read_text('ascii').splitlines():
        h,name=line.split('  ')
        q=root/name
        check(re.fullmatch('[a-f0-9]{64}',h)and q.resolve()==q and q.is_file()and q.is_relative_to(root))
        check(name not in seen and hashlib.sha256(q.read_bytes()).hexdigest()==h)
        seen.add(name)
    check({p.relative_to(root).as_posix() for p in root.rglob('*')if p.is_file()}==seen|{'SHA256SUMS'},'Use a separate empty directory')
    sys.path.insert(0,str(root/'round2b'))
    from run import verify
    r=root/'round2b/r01'
    check(hashlib.sha256((r/'receipt.json').read_bytes()).hexdigest()=='2f459559d223160fb032e570ec0f88504eedacbbd75fe37c2fa810aac9a02e4f')
    verify(r,'5ac58f8d8a5793cc24c6da6b0f23cd46cc1b58baeb8fdec22023326dd43d5f64')
    print('Rebuilt 1,764 monthly rehearsals and 225 paths. Empty shortlist means no strategy qualified.')
