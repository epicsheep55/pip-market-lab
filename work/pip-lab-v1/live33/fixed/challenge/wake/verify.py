"""Portable frozen-source audit. Run under Python 3.12 -I -S."""
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys

HERE=Path(__file__).resolve().parent
FILES=('verify.py','Owners.json','Review.md','scope.py','focused.py','granularity.py',
       'reference/verify.py','reference/Review.md','critic/verify.py','critic/Review.md')

def replay():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)):
        raise RuntimeError('use Python 3.12 -I -S with assertions enabled')
    artifacts={k:sha256((HERE/k).read_bytes()).hexdigest() for k in FILES}
    owners=json.loads((HERE/'Owners.json').read_bytes())
    assert [(o['id'],o['file']) for o in owners]==[('challenge','scope.py'),
        ('reference','reference/verify.py'),('critic','critic/verify.py')]
    assert owners[0]['checks']==['focused.py','granularity.py']
    def evaluate(name):return runpy.run_path(str(HERE/name))['verify']()
    parts={o['id']:evaluate(o['file']) for o in owners}
    scope,clock,caller=parts.values()
    leg=evaluate('focused.py')
    granularity=evaluate('granularity.py')
    assert sorted(scope['changed']+scope['added'])==clock['changed']
    assert clock['python_counts'][0]-1==caller['unchanged_python_files']==293
    assert clock['max_sleeps']==scope['wait_sites']==3
    assert clock['progress_waits_ns']==[v*1000 for v in leg['fixed']['wait_us']]
    assert clock['focused_tests']==leg['amended']['passed']==7
    assert clock['frozen_waits']==len(leg['extra']['zero_progress']['wait_us'])==2
    assert caller['repaired_exit_us']==leg['fixed']['sent'][0]==2_115_625
    assert caller['guarded_retries']==0 and caller['provider_rejections']==12 and caller['unguarded_comparisons']==8
    assert caller['external_requests']==leg['external']==granularity['illustration']['external_requests']==0
    assert scope==evaluate('scope.py')
    assert artifacts=={k:sha256((HERE/k).read_bytes()).hexdigest() for k in FILES}
    return dict(artifacts=artifacts,checks=parts,legs=leg,granularity=granularity)

def verify():
    body=(json.dumps(replay(),sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')
    assert body==(HERE/'Receipt.json').read_bytes()
    return dict(receipt=sha256(body).hexdigest(),control_passed=4,revised_passed=7,
                modeled_boundaries=480,guarded_retries=0,external_requests=0)

if __name__=='__main__':print(json.dumps(verify(),sort_keys=True))
