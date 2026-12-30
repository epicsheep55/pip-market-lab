"""Copy to new revision and pin the method before the verifier sees the inputs."""
import hashlib,json,sys,pathlib,traceback,runpy
base=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(base))
import proof
proof.require_env()
proof.pin('Frozen.json')
rev=sys.argv[1]
if not (rev.isalnum()and rev.startswith('REV')):raise ValueError()
dest=base/rev
dest.mkdir(exist_ok=True)
def write(f,blob):
    if not f.exists():
        with f.open('xb')as h:h.write(blob)
    assert f.read_bytes()==blob
src=base/(rev+'.json')
rw=json.loads(src.read_bytes())
for n in ('proof.py','run.py','earlier.py','book.py','Scope.md'):
    b=(base/n).read_text(encoding='utf8')
    if n=='proof.py':b=b.replace("LAB=HERE.parents[1]","LAB=HERE.parents[2]").replace("TEAMS=HERE.parent","TEAMS=HERE.parents[1]").replace("('Scope.md','proof.py'","('Scope.md','ReaderChanges.json','proof.py'")
    for aa,bb in rw.get(n,[]):
        assert b.count(aa)==1,aa
        b=b.replace(aa,bb)
    write(dest/n,b.encode('utf8'))
write(dest/'ReaderChanges.json',src.read_bytes())
del sys.modules['proof']
try:runpy.run_path(str(dest/'run.py'),run_name='__main__')
except Exception:
    err=traceback.format_exc().replace(str(base.parent.parent.parent.parent.parent),'$PROJECT')
    write(dest/'Stopped.txt',err.encode())
    print(err[-760:])
    sys.exit(1)
