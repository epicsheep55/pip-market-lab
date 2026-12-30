"""Seal baseline-only witnesses before evaluating an isolated wrapper."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE=Path(__file__).resolve().parent
FILES=('baseline.py','clock_checks.py','last_check.py','proofs.py','reference/verify.py',
       'reference/Review.md','critic/verify.py','critic/Review.md')
PLAN='700a0261ac6c516826917e4ec9912fde5ebf4cf38f2dc62c1b8ac7344c960860'

def get(name):return runpy.run_path(str(HERE/name))

def replay():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)):
        raise RuntimeError('use isolated Python 3.12 -I -S with assertions enabled')
    assert sha256((HERE.parents[1]/'operator/sixty/Plan.md').read_bytes()).hexdigest()==PLAN
    pins={k:sha256((HERE/k).read_bytes()).hexdigest() for k in FILES}
    reference=get('reference/verify.py')['verify']()
    critic=get('critic/verify.py')['verify']()
    proofs=get('proofs.py')['verify']()
    worker=get('clock_checks.py')['run_child']
    baseline=worker('before')
    pressure=worker('pressure')
    assert not reference['wrapper_tested'] and reference['total_adverse']==58
    assert critic['baseline_only'] and not critic['blocked_duplicate_ends_enrollment']
    assert not baseline['duplicate']['stopped'] and baseline['duplicate']['results']==[200,'blocked',200]
    assert all(baseline[str(k)]['stopped'] for k in critic['provider_stops'])
    assert not pressure['normal']['stop_at_mock_start'] and pressure['stop']['stop_at_mock_start']
    assert pressure['slow']['mock_start_ns']==20_000_000_000
    assert pins=={k:sha256((HERE/k).read_bytes()).hexdigest() for k in FILES}
    return dict(plan=PLAN,artifacts=pins,reference=reference,critic=critic,proofs=proofs,
                before=baseline,pressure=pressure,wrapper_tested=False,external_requests=0)

def verify():
    raw=(json.dumps(replay(),sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')
    assert raw==(HERE/'Baseline.json').read_bytes()
    return sha256(raw).hexdigest()

if __name__=='__main__':print(verify())
