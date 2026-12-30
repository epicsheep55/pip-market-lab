"""Freeze public documentation without touching the installed application or trading state."""
from paired import *
import re,zipfile
from io import BytesIO
OUT=ROOT.parents[1]/"outputs/Pip-Forward-Check"
FIXED='6fa3a42c27d85102f116b4d10eab45aa34f10830a88892226ef3111eb1cb4578'
PAIR='d7eafa977e93b1a802ec9d262c04903d4aa57eea61e0183a98dccb18da62210a'
PUBLIC=['locked.json','paired_lock.json','plan.md','pair.md']
def certificates():
    check(digest(ROOT/'locked.json')==FIXED and digest(ROOT/'paired_lock.json')==PAIR)
    a=verify();b=load(ROOT/'paired_lock.json')
    check(b['files']==footprint_pair() and b['at']<START)
    return a,b
def output(name,content,base=OUT):
    check(bool(re.fullmatch('[A-Za-z0-9_.-]+',name)))
    check(base.resolve()==base and not base.is_symlink())
    base.mkdir(parents=False,exist_ok=True)
    file=base/name
    check(file.resolve()==file and not file.is_symlink())
    if isinstance(content,str):content=content.encode('utf8')
    if file.exists():check(file.read_bytes()==content,'immutable export differs')
    else:
        with file.open('xb')as f:f.write(content)
    check(file.read_bytes()==content)
    return digest(file)
def publish():
    a,b=certificates()
    for k in PUBLIC:output(k,(ROOT/k).read_bytes())
    output('Protocol.txt',
        "Pip research   /   Price study and watch-only diagnostics"+'\n\n'
        +'Main study fixed at '+utc(a['when'])+' UTC\n'+FIXED+'  locked.json\n'
        +'Paired signal check fixed at '+utc(b['at'])+' UTC\n'+PAIR+'  paired_lock.json\n\n'
        +'Decisions start '+utc(START)+' UTC\nMidpoint '+utc(MID)+' UTC\nLast modeled exit '+utc(END)+' UTC\n\n'
        +'plan.md describes the four strategies, two controls, cost assumptions and pass criteria.\n'
        +'pair.md describes the separate review of real scanner ballots. Neither test can authorize a swap.\n'
        +'The addresses in locked.json are public Solana tokens and pools. No personal wallet data is included.\n'
        +'SHA-256 checksums detect local file changes. They are not an independent timestamp service.\n')
    print('Public record',utc(a['when']),utc(b['at']),len(PUBLIC)+1)
if __name__=='__main__':publish()
