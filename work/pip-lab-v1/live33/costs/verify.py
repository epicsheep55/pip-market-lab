"""Offline synthetic checks only. No scanner imports, mutable app or account reads."""
import ast
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
PINS = {
    'live33/costs/Source.json':'7ea5178a5da88442c00f7aa6ddb8953207ef6d4a46db4a254e61b50a5c96b105',
    'live33/costs/Cross.json':'baa77a3af06f9e1db347b971cb140ff943db1ff883f54df23ed27b5ff93f6a38',
    'live33/execution/Pair.json':'761607a7db0b0d06b1eec72a24ced0b36bff0958a802e07950c72d7c0b6cf1c9',
    'progress50/steps/amounts/README.md':'be5dcec70673b04c2906d05b6e11f3314c881fc1c4bcb055fda8bbcc910b3924',
    'progress50/costs/round43/Review.md':'fe7f46255124f338d314e2d29525af5fc13711fe2bd3b559a23fefc628c67483',
}


def sha(p):
    return sha256(p.read_bytes()).hexdigest()


def pack(obj):
    return (json.dumps(obj,indent=2,sort_keys=True,allow_nan=False)+'\n').encode('ascii')


def source_check(guard):
    assert all(sha(LAB/k)==v for k,v in PINS.items())
    steps = LAB/'progress50/steps'
    base = steps/'screen/before'
    fingerprints = json.loads((HERE/'Source.json').read_bytes())
    for name,row in fingerprints.items():
        assert sha(base/name)==row['sha256']
        lines = (base/name).read_text(encoding='utf8').splitlines()
        fragment = '\n'.join('\n'.join(lines[lo-1:hi]) for lo,hi in row['lines'])
        if name=='data/entry_quotes.py':
            assert fragment==row['excerpt'] and guard((base/name).read_text(encoding='utf8'))
        assert sha256(fragment.encode('utf8')).hexdigest()==row['excerpt_sha256']
    # Inspect sealed collector metadata, never execute it or open the projection.
    link = (HERE/'critic/link.md').read_text(encoding='utf8')
    for method in ('amounts/capture','grouping/read','revisit/collect','diagnosis/observe','impact/record'):
        assert sha(steps/(method+'.py')) in link
    tree = ast.parse((steps/'diagnosis/observe.py').read_text(encoding='utf-8-sig'))
    pins, = (ast.literal_eval(s.value) for s in tree.body if isinstance(s,ast.Assign)
             and any(isinstance(t,ast.Name) and t.id=='PINS' for t in s.targets))
    assert pins[8]==fingerprints['data/entry_quotes.py']['sha256']
    return len(fingerprints)


def mapping(size,assessment,estimate):
    eligible = set()
    for args in product((800,828,1000),(True,False),(49999,50000,100000),(2,3)):
        plan = size(*args)
        eligible.add((plan['entry'],plan['gas']))
    distinct = estimate['cases']
    assert eligible=={(r['amount'],r['gas']) for r in distinct} and len(eligible)==6
    table = []
    for case in distinct:
        p,g = case['amount'],case['gas']
        def evaluate(back):
            body = dict(entry_quote_raw=p,tokens_quote_raw=53,reverse_input_raw=53,
                        return_quote_raw=back,impact_pct='0.25')
            return assessment(p,g,body,verified=True,age_ms=2000,span_ms=1200)
        need = evaluate(p)['need_back']
        first = evaluate(need)
        assert first['coverage'] and first['verdict']=='meets_95'
        assert first['entry_with_fee_micro']==p+g and first['net_micro']*20==19*p
        lower = evaluate(need-1)
        assert lower['coverage'] and lower['verdict']=='fails_95' and lower['shortfall_micro']==1
        assert evaluate(first['restore_before_rent'])['net_micro']==p
        table.append(dict(**case,entry_with_fee=first['entry_with_fee_micro'],
                          need_back=need,restore=first['restore_before_rent'],
                          before_rent_short_at_min=p-first['net_micro']))
    return table


def direct_bound():
    # These are aggregate labels only. The price rows are never loaded.
    report = (LAB/'progress50/steps/amounts/README.md').read_text(encoding='utf8')
    assert '| Reviews | 151 | 88 |' in report and '| Of those, usable price summary | 1 | 0 |' in report
    assert '61 reviews stopped at safety checks and seven lacked a recent sale' in report
    assert 'Ten were blocked on buy impact and seven on sale impact' in report
    assert 'Two used a different pool and one had a bridge issue' in report
    stops,impact,wrong = 61+7,10+7,2
    remaining = 88-stops-impact-wrong
    assert remaining==1
    return dict(closed_half_usdc_reviews=88,excluded_before_pricing=stops,
                impact=impact,wrong_pool=wrong,bridge=remaining,lower=0,upper=remaining,
                confirmed=0,requires_matching_running_code=True)


def build():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site
            and sys.flags.isolated and sys.dont_write_bytecode and len(sys.argv)==1):
        raise SystemExit('Use Python 3.12 -B -I -S with no arguments')
    names = ('watch','bridge','critic/challenge','critic/cross',
             'reversal/size','reversal/macro','reversal/retry','reversal/estimate','reversal/guard')
    modules = {n:run_path(str(HERE/(n+'.py'))) for n in names}
    sections = source_check(modules['reversal/guard']['check'])
    assess = modules['watch']['assess']
    size = modules['reversal/size']['watch']
    src,cross = modules['bridge']['exercise'](assess)
    assert (HERE/'Cross.json').read_bytes()==pack(cross)
    assert modules['critic/cross']['check'](src,cross)==4
    checks = {n:modules[n]['tests']() for n in
              ('critic/cross','reversal/size','reversal/retry','reversal/estimate','reversal/guard')}
    checks['critic/challenge'] = modules['critic/challenge']['tests'](assess)
    checks['reversal/macro'] = modules['reversal/macro']['tests'](size)
    assert all(type(x) is int and x>0 for x in checks.values())
    table = mapping(size,assess,modules['reversal/estimate']['example']())
    owners = json.loads((HERE/'Owners.json').read_bytes())
    assert {r['id'] for r in owners}=={'costs','critic','reversal'}
    assert len(owners)==len({r['file'] for r in owners})==3
    assert all((HERE/r['file']).is_file() for r in owners)
    methods = {n:sha(HERE/n) for n in ['Plan.md','Owners.json','verify.py',*(n+'.py' for n in names)]}
    result = dict(id='PIP-462',inputs=PINS,sections_verified=sections,
                  assumptions='Reference-only. Generic par. Whole micro-USDC and microdollars. Gas is per leg.',
                  checks=checks,methods=methods,watch_conditions=table,
                  retry=modules['reversal/retry']['example'](),
                  macro=modules['reversal/macro']['example'](size),
                  coverage_erased_by_gas_only=False,
                  conditional_direct_retry_bound=direct_bound(),
                  cross_outcomes=[r['result']['verdict'] for r in cross['cases']],
                  fees_observed=False,market_observations=0,verified_trades=0,live_authority=False)
    return pack(result)


def receipt():
    names = ['Review.md','Handoffs.md','Result.json','critic/causality.md',
             'critic/bounds.md','critic/link.md','reversal/size.md']
    return pack(dict(task='PIP-462',files={n:sha(HERE/n) for n in names}))


if __name__=='__main__':
    data = build()
    assert data==(HERE/'Result.json').read_bytes()
    release = receipt()
    assert release==(HERE/'Release.json').read_bytes()
    print('PIP-462 verified',sum(json.loads(data)['checks'].values()),
          'synthetic checks, six distinct size and gas settings, four labeled parser controls')
    print('Release SHA-256',sha256(release).hexdigest())
