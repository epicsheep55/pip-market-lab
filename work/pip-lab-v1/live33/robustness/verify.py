"""Read-only PIP-463 verification. Run at the lab root with Python 3.12 -B -I -S."""
from hashlib import sha256
from importlib import import_module
from pathlib import Path
import json
import sys

if (sys.version_info[:2]!=(3,12) or not sys.flags.no_site or not sys.flags.isolated
        or not sys.dont_write_bytecode or not __debug__):
    raise SystemExit("Use Python 3.12 -B -I -S")
HOME=Path(__file__).resolve().parent
sys.path.insert(0,str(HOME))
BASE='46861352a027baf4e3cc9ce306a3cdf8c3bccf65545288e64b8b97a51e8a1596'
OWNERS=[
    dict(id='robustness',task='Reconcile voter outcomes, implement bounded recovery and correct deadline telemetry',
         file='budget/data/feeds.py'),
    dict(id='peer_drop',task='Trace macro outages, cache age and independent final-report counts',
         file='peer_drop/staged/test.py'),
    dict(id='critic',task='Challenge risk vetoes, priority, cancellation and concurrent cohorts',
         file='critic/staged/check.py')]
SUITES=('ballots','peer_drop.outages','critic.outages','peer_drop.retry_date','peer_drop.freshness',
        'peer_drop.guard','critic.gate_test','critic.wrapper','transient','integration','critic.prior',
        'peer_drop.expiry','peer_drop.reserved','critic.screen','stage_check','peer_drop.staged.test',
        'critic.staged.check')


def encode(d):
    return (json.dumps(d,sort_keys=True,indent=2,ensure_ascii=True,allow_nan=False)+'\n').encode('ascii')


def sha(p):
    return sha256(p.read_bytes()).hexdigest()


def build():
    assert sha(HOME/'baseline/feeds.py')==BASE
    for path in ('next/data/feeds.py','next/tests/test_safety_recovery.py'):
        compile((HOME/path).read_bytes(),path,'exec')
    out={n:import_module(n).run() for n in SUITES}
    b=out['ballots']['scenarios']
    assert len(b)==14 and b['three_reports_missing']['risk_outage']
    assert not b['audit_at_601']['risk_outage'] and b['audit_at_601']['votes'][0]['vetoes']==['RUG_GUARD']
    assert all(x['yes']==11 and not x['tally_pass'] for x in b['three_reports_missing']['votes'])
    assert len(out['peer_drop.staged.test'])==24
    assert out['critic.staged.check']['priority_orders']==108 and out['critic.staged.check']['overlapping']==2
    assert out['stage_check']==dict(cases=6,failures=0,skipped=0,io='synthetic')
    out['budget.check']=import_module('budget.check').run()
    checks=encode(out)
    receipt=dict(study='PIP-463',baseline_sha256=BASE,experiments='isolated source and synthetic responses',
        observed_market_evidence=False,new_market_sales=0,installed_by_team=False,live_changes=False,
        staged_files=['budget/data/feeds.py','budget/tests/test_safety_recovery.py'],
        initial_stage_files=['next/data/feeds.py','next/tests/test_safety_recovery.py'],
        deployment_tests=out['budget.check']['deployment_suite'],
        corrected_deadline_cases=out['budget.check']['changed'],
        decision='Offline checks passed. A connection retry cannot substitute for an accepted report.',
        distinction='A nonempty batch needs both timestamps on the same token. Actual risk voters also require freshness and valid evidence.',
        zero_reports_and_three_candidates=bool(b['three_reports_missing']['risk_outage']),
        fixed_interval_seconds=5,maximum_extra_requests_per_batch=1,quote_age_limit=120,
        active_safety_vetoes=['RUG_GUARD','MACRO_CHIEF'],
        detail='Distinct reports finally missing because of ConnectTimeout, excluding recovered reports.',
        checks={k:out[k] for k in ('stage_check','critic.staged.check','critic.wrapper','critic.screen')},
        voter_fragments=out['ballots']['fragment_hashes'],
        files={p.relative_to(HOME).as_posix():sha(p) for p in sorted(HOME.rglob('*.py'))},
        proof_sha256=sha256(checks).hexdigest(),owner_sha256=sha256(encode(OWNERS)).hexdigest())
    return {'Owners.json':encode(OWNERS),'Checks.json':checks,'Result.json':encode(receipt)}


def main():
    recorded=json.loads((HOME/'Result.json').read_bytes())
    for name,h in recorded['files'].items():
        assert sha(HOME/name)==h,name
    assert len({o['id'] for o in OWNERS})==len({o['file'] for o in OWNERS})==len(OWNERS)==3
    for o in OWNERS:
        assert (HOME/o['file']).is_file()
    for key,raw in build().items():
        assert (HOME/key).read_bytes()==raw,key
    print('PIP-463 verified. 17 original suites plus caller-deadline checks, 7 deployment tests and 108 arrival orders.')
    print('Result SHA-256',sha(HOME/'Result.json'))


if __name__=='__main__':
    main()
