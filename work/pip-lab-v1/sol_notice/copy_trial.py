"""Controlled difference between two source-only copies. No running app access."""
from pathlib import Path
from hashlib import sha256
import json,sys,difflib
H=Path(__file__).resolve().parent
E=H.parent/'entry_clock'
CONTROL=E/'boundary3/scratch'
TRIAL=H/'scratch'
M='0fb7893892e0d3537234b1f094945bd8233d3eeb32f0d369352fa7c7b8c56fae'
RUNNER='9f9e653d193e507b4a2f61d7fd34aa426d60e81f7e1bf0c64c698d8d0e4ca351'
def check(v):
    if not v:raise RuntimeError('Unexpected file or source')
def sha(b):return sha256(b).hexdigest()
def read(p,h=None):
    check(p.resolve()==p and p.is_relative_to(H.parent) and p.is_file()and p.stat().st_size<6000000)
    b=p.read_bytes()
    check(h is None or sha(b)==h)
    return b
def save(p,b):
    check(p.resolve()==p and p.is_relative_to(H))
    if not p.exists():
        p.parent.mkdir(parents=True,exist_ok=True)
        with p.open('xb')as f:f.write(b)
    check(read(p)==b)
def replace(b,before,after):
    check(b.count(before)==1)
    return b.replace(before,after)
def write():
    ref=json.loads(read(E/'Trial-3.json',M))
    source={k:read(CONTROL/k,h)for k,h in ref.items()}
    labels=read(H/'messages.inc')
    code=read(H/'explain.inc')
    check(b'async ' not in code and b'print(' not in code)
    before=b'    _require(_account(after[0], SYSTEM, 0, 0)[0] == sol - rent - cost,\n             "Unexpected SOL movement")'
    after=b'    ending = _account(after[0], SYSTEM, 0, 0)[0]\n    if ending != sol - rent - cost:\n        raise PreflightError(_balance_reason(message, simulated, sol, rent, cost, ending))'
    preamble=b'async def _prepare('
    s='live/preflight.py';t='live/session.py';test='tests/test_balance_reason.py'
    a=b'    "Unexpected SOL movement": "The trial swap would move unexpected SOL",\n'
    check(test not in source and len(source)==330)
    trial=source.copy()
    trial[s]=replace(replace(source[s],before,after),preamble,code+b'\n\n'+preamble)
    trial[t]=replace(source[t],a,a+labels)
    trial[test]=read(H/'test_balance_reason.py')
    pieces=[]
    for k,b in trial.items():
        if k in (s,t,test):
            compile(b,k,'exec')
            pieces.extend(difflib.unified_diff(source.get(k,b'').decode().splitlines(True),b.decode().splitlines(True),'a/'+k,'b/'+k))
        save(TRIAL/k,b)
    save(H/'offline.py',read(CONTROL.parent/'offline.py',RUNNER))
    manifest=(json.dumps({k:sha(b)for k,b in trial.items()},indent=2,sort_keys=True)+'\n').encode()
    diff=''.join(pieces).encode()
    save(H/'Trial.json',manifest);save(H/'Changes.diff',diff)
    save(H/'Study.json',(json.dumps(dict(earlier=M,trial=sha(manifest),patch=sha(diff),runner=RUNNER,
        method={name:sha(read(H/name))for name in ('Plan.md','copy_trial.py','explain.inc','messages.inc','test_balance_reason.py')}),indent=2,sort_keys=True)+'\n').encode())
    print(sha(manifest),sha(diff))
if __name__=='__main__':write()
