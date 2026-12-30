"""Read-only checks of test dictionaries and public source fingerprints."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import sys

HERE = Path(__file__).resolve().parent
TRIAL = HERE.parent/'operator/trial01.json'
PRIOR = HERE.parent/'costs/next/Candidate.json'
FILES = ('Plan.md','Trial.json','Owners.json','aggregate.py','verify.py',
         'reversal/fields.py','reversal/unknown.py','critic/challenge.py',
         'critic/consistency.py','Handoffs.md','Review.md','Result.json')


def pack(d):
    return (json.dumps(d,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')


def digest(f):
    return sha256(f.read_bytes()).hexdigest()


def sources(staged=False):
    frozen = HERE/'Trial.json'
    assert digest(frozen)=='0ebb4699589a7230d23132b0db0c2a1c751cddeffbb280ecd4fce86c859b8a3e'
    proof = json.loads(frozen.read_bytes())
    assert TRIAL.name==proof['name'] and digest(TRIAL)==proof['manifest_sha256']
    assert digest(PRIOR)=='ce418e70439cbcc226b483b66012767cb629efb5c1737207841a5e762285a1f9'
    prior = json.loads(PRIOR.read_bytes())
    checked = {k:v['checked'] for k,v in prior['files'].items()}
    checked['core/quote_monitor.py'] = prior['monitor_sha256']
    data = json.loads(TRIAL.read_bytes())
    assert sorted(checked)==proof['matches_prior'] and len(checked)==12
    assert proof['files']==dict(checked,**{p:data[p] for p in (
        'core/storage.py','data/cost_preview.py','tests/test_entry_quotes.py',
        'tests/test_quote_units.py','tests/test_account_costs.py','tests/test_cost_preview_next.py')})
    for name,sha in proof['files'].items():
        assert data[name]==sha, name
        if staged:
            assert digest(TRIAL.parent/'staged'/name)==sha, name
    return dict(trial01=proof['manifest_sha256'],files=len(proof['files']),
                matched_previous=len(checked),trial_subset=digest(frozen))


def fake(p,b,g):
    amount = p/1_000_000
    return dict(mode='live',source='live',event='skip',entered=False,reference_only=True,
                quote_coverage=True,quote_status='Two-way quote checked',amount=amount,
                plan=dict(amount=amount,gas_usd=None if g is None else g/1_000_000),
                evidence=dict(quote_full=True,quote_status='verified',entry_quote_raw=p,
                              tokens_quote_raw=10,return_quote_raw=b,impact_pct=.25,
                              quote_usdc_price=None))


def fixtures(fn):
    # Fixed reference boundaries, not extracted observations.
    limits = []
    for p,g,t,r in ((500000,20000,515000,540000),(500000,30000,535000,560000),
                    (820000,20000,819000,860000)):
        assert t*20==19*p+40*g and r==p+g+g
        limits.append(dict(principal=p,per_leg_estimate=g,need95=t,restore_before_rent=r))
    a,b = fake(500000,515000,20000),fake(820000,819000,20000)
    labels = fn([a,b],independently_checked=True)
    first,second = (labels['buckets'][x] for x in ('500000','820000'))
    assert first['gross_gap']=='positive' and second['gross_gap']=='negative'
    for v in (first,second):
        assert v['modeled_95']=='meets' and v['modeled_cash']=='negative'
    unknown = fn([a,b,fake(500000,540000,None)],independently_checked=True)
    assert unknown['buckets']['500000']==dict(first,modeled_95=None,modeled_cash=None)
    assert unknown['buckets']['820000']==second
    held = fn([a,b])
    assert held==dict(status='withheld',buckets=None,verified_trades=0,live_authority=False)
    return dict(policy_micro_at_par=limits,
                synthetic_examples=dict(exact_95=labels,missing_estimate=unknown,no_precheck=held))


def build(staged=False):
    provenance = sources(staged)
    fn = run_path(str(HERE/'aggregate.py'))['aggregate']
    checks = {}
    for name in ('reversal/fields','reversal/unknown','critic/challenge','critic/consistency'):
        test = run_path(str(HERE/(name+'.py')))['tests']
        n = test(fn) if name.startswith('critic/') else test()
        assert type(n) is int and n>0
        checks[name] = n
    return dict(scope='synthetic_only',actual_records_read=False,verified_trades=0,
                live_authority=False,checks=checks,source=provenance,**fixtures(fn))


def release():
    return dict(files={n:digest(HERE/n) for n in FILES})


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site
            and sys.flags.isolated and sys.dont_write_bytecode and sys.argv[1:] in ([],['--staged'])):
        raise SystemExit('Use isolated Python 3.12 -B -I -S with optional --staged')
    assert pack(release())==(HERE/'Release.json').read_bytes()
    result = build(staged=bool(sys.argv[1:]))
    assert pack(result)==(HERE/'Result.json').read_bytes()
    print('PASS',result['scope'],result['checks'],'staged source rechecked',bool(sys.argv[1:]))
