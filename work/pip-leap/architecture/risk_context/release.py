"""Offline supporting data. The reader comparison is untouched."""
from causes import *
import zipfile,io
SITE=ROOT.parents[3]/'outputs/Pip-Leap/Desk'
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):
    need(p.is_file()and not p.is_symlink()and p.resolve()==p and p.stat().st_size<800000)
    return p.read_bytes()
def pack(hour,pin):
    a=read(ROOT/f'Cause-{hour}.json')
    need(sha(a)==pin and hour in HOURS)
    b=read(ROOT.parent/'normal/checks'/f'after-{hour}.json')
    t=json.loads(a);base=json.loads(b)
    need(t['through']==hour and t['source']==sha(b)and base['pin']==LOCK)
    verify(t,base)
    src={n:read(ROOT/n)for n in ('causes.py','check.py','test_reasons.py','Scope.md')}
    src.update({'Counts.json':a,'Source.json':b})
    src['SHA256SUMS']=''.join(sha(x)+'  '+n+'\n' for n,x in sorted(src.items())).encode()
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w')as z:
        for name,x in sorted(src.items()):z.writestr(zipfile.ZipInfo(name,(2026,12,27,19+min(4,hour),0,0)),x,compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()
def place(p,b):
    need(p.resolve()==p and not p.is_symlink())
    if not p.exists():
        with p.open('xb')as out:out.write(b)
    need(read(p)==b)
def main(h,pin,mode):
    need(mode in ('stage','publish','verify'))
    data=pack(h,pin);name=f'Risk-{h}.zip'
    if mode=='stage':place(ROOT/name,data)
    else:
        need(read(ROOT/name)==data)
        if mode=='publish':place(SITE/name,data)
        need(read(SITE/name)==data)
    print(mode,name,sha(data))
if __name__=='__main__':main(int(sys.argv[1]),sys.argv[2],sys.argv[3])
