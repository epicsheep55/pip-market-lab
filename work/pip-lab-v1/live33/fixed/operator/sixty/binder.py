"""Bind operator-reviewed offline receipts to a single public-only registration. No client."""
from pathlib import Path
from hashlib import sha256
import json, os, sys, runpy
H=Path(__file__).resolve().parent
BASE=H.parents[1]
PIN={"v4.py":"c649862aeb6ae6d13737f9af40f22fbd14a40ae953da05776a1c734758d9387f","controls4.py":"3622e26295c966c4d3f80e71df708c2a17a9438afc151639a05b7b9f6cf7be38","Sources.json":"b218a5faa3f500e153a1b2bdd7c26773b98c68b287fb27d51c4305f23a3d6917","Plan.md":"700a0261ac6c516826917e4ec9912fde5ebf4cf38f2dc62c1b8ac7344c960860"}
LAUNCHER='93f7c0add6d5fe2d07dc0389f6b0b7e50e759595b769fd4886f0e138ca9fbfa4'
def need(ok):
    if not ok:raise ValueError('review required')
def digest(path):return sha256(path.read_bytes()).hexdigest()
def run(p):return runpy.run_path(str(BASE/p))
def check():
    need(sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    need(not (H/'one').exists() and not (H/'STOP').exists() and not (H/'Preflight.json').exists())
    need(digest(H/'observe.py')==LAUNCHER and all(digest(H/n)==v for n,v in PIN.items()))
    labels={'authority':'challenge','denominator':'evidence50','timing':'validation','trace':'dataset'}
    approved=H/'Signoffs.json'
    need(len(sys.argv)==2 and digest(approved)==sys.argv[1])
    signed=json.loads(approved.read_bytes())
    need(set(signed)==set(labels))
    checks={}
    for name,team in labels.items():
        files=signed[name]
        need(len(files)>=2)
        for file,pin in files.items():
            f=BASE/file
            need(f.resolve().is_relative_to(BASE/team/'sixty') and f.is_file() and digest(f)==pin)
        checks[name]={'proof':files,'accepted':True}
    period=run('dataset/sixty/release4.py')['expected']
    release=period()
    need(release['code']==PIN['v4.py'] and release['plan']==PIN['Plan.md'])
    need(release['pins']==json.loads((H/'Sources.json').read_bytes()))
    check=run('dataset/sixty/audit.py')['check']
    scientific=run('evidence50/sixty/trial.py')['examine'](H/'synthetic4',release['code'])
    need(len(scientific['cases'])==16 and scientific['unproved']==[] and scientific['credit']==0)
    outcomes={}
    for case,data in sorted(scientific['cases'].items()):
        packet=H/'synthetic4'/case
        files={p.name:p.read_bytes()for p in packet.glob('*.json')}
        seals={n:sha256(v).hexdigest() for n,v in files.items()}
        verified=check(files,period(synthetic=True),seals=seals)
        need(verified['ok'] and verified['seals_verified'] and not verified['errors'])
        need(verified['complete']==(case not in ('rank','access')))
        need(data['fresh']==(case=='positive') and data['expected_branch'] is True)
        need(not check(files,release,seals=seals)['ok'])
        outcomes[case]=dict(digest=sha256(json.dumps(seals,sort_keys=True).encode()).hexdigest(),
            reason=data['observed_branch'],fresh=data['fresh'],assigned=data['assignment_fraction'])
    receipt=dict(launcher=LAUNCHER,pins=PIN,checks=checks,release=release,eligible=True,cases=len(outcomes),
        wrong_branches=scientific['unproved'],external_attempts=0,late=0,trade_permission=False,
        eligibility='Single anonymous 12-position research window. All controls are synthetic.',
        late_definition='Number of stale cases falsely credited in the synthetic controls.',
        outcomes=outcomes,binder=digest(Path(__file__)),signed=digest(approved))
    with (H/'Preflight.json').open('xb')as f:
        f.write((json.dumps(receipt,indent=1,sort_keys=True,allow_nan=False)+'\n').encode('ascii'))
        f.flush()
        os.fsync(f.fileno())
    print(digest(H/'Preflight.json'))
if __name__=='__main__':check()
