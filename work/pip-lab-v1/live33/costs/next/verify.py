"""Reproduce a closed review without loading installed code, staged modules or services."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json,sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]


def read(name):
    return json.loads((HERE/name).read_bytes())


def digest(data):
    return sha256(data).hexdigest()


def pack(value):
    return (json.dumps(value,indent=2,sort_keys=True,allow_nan=False)+'\n').encode('ascii')


def check_source(policy,pipeline,candidate,detail):
    orig = policy['BEFORE']
    start = read('Initial-source.json')
    files = candidate['files']
    name = pipeline['NAME']
    assert set(start)==set(files)==set(policy['FILES'])
    # A strict byte check flagged a monitoring edit. Recover the exact earlier
    # revision and check all subsequent monetary decisions independently.
    lines = (orig/name).read_bytes().splitlines(True)
    for item in reversed(read('Monitor-additions.json')):
        lines.insert(item['after'],item['added'].encode())
    first = b''.join(lines)
    assert start[name]['identical'] is False and digest(first)==start[name]['checked']
    assert pipeline['equivalent']((orig/name).read_bytes(),first)
    for path,row in files.items():
        before = (orig/path).read_bytes()
        assert digest(before)==start[path]['before']==row['before']
        if path==name:
            after = pipeline['replay'](before,candidate['pipeline_delta'])
            assert pipeline['equivalent'](before,after)
        elif path=='data/market_checks.py':
            after = pipeline['replay'](before,detail['freshness'])
        else:
            assert row['same_terms'] and row['identical']
            after = before
        assert digest(after)==row['checked'] and (after==before)==row['identical']
    assert digest(detail['monitor'].encode())==candidate['monitor_sha256']
    assert pipeline['monitor_fields'](detail['monitor'])==candidate['monitor_fields']
    assert policy['RETRY']((orig/policy['PARSER']).read_text(encoding='utf-8-sig'))
    return dict(identical=[k for k,r in files.items() if r['identical']],
                changed=[k for k,r in files.items() if not r['identical']],
                route_money_bindings_match=True,monitor_fields=candidate['monitor_fields'],
                pipeline=files[name]['checked'],monitor=candidate['monitor_sha256'])


def trials(classify,make,amounts):
    rows = []
    for gas in (20_000,30_000):
        fixture = make()
        raw = classify(fixture,gas)
        probe = classify(make(reference=True),gas)
        assert probe['coverage'] is False and probe['net_micro'] is None
        a = amounts(500000,499842,gas)
        assert raw['coverage'] and raw['verdict']=='fails_95'
        pairs = dict(net='net_micro',need95='need_back',shortfall='shortfall_micro',
                     entry='entry_with_fee_micro',restore='restore_before_rent')
        assert all(a[k]==raw[v] for k,v in pairs.items())
        assert a['cash_change']==499842-a['restore']==a['net']-500000
        for q in (a['need95'],a['restore']):
            for n in (q-1,q,q+1):
                case = classify(make(n),gas)
                assert case['coverage'] and not case['executable'] and case['verified_trades']==0
                assert (case['verdict']=='meets_95')==(n>=a['need95'])
                assert (case['net_micro']>=500000)==(n>=a['restore'])
                assert not classify(make(n,reference=True),gas)['coverage']
        rows.append(dict(invented_minimum=499842,gas=gas,measured_candidate=True,
                         before_rent=True,executable=False,**a))
    return rows


def build():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site
            and sys.flags.isolated and sys.dont_write_bytecode and len(sys.argv)==1):
        raise SystemExit('Use isolated Python 3.12 -B -I -S, no arguments')
    for key,sha in (('../watch.py','75e6543bace6493f64e721a06d6828d7f42782109897ffd30668d2128ccd7045'),
                    ('../reversal/guard.py','52ed6464ab16497c95b1a15ec488e18e774d16c69b54704a9a316526cd333cf4')):
        assert digest((HERE/key).read_bytes())==sha
    names = ['classify','receipt','policy','pipeline','reversal/amounts','reversal/quoted',
             'reversal/stop','critic/challenge','critic/no_minimum']
    modules = {n:run_path(str(HERE/(n+'.py'))) for n in names}
    classify = modules['classify']['classify']
    tally = modules['receipt']['reference_tally']
    checks = {n:modules[n]['tests']() for n in ['policy','reversal/amounts','reversal/quoted','reversal/stop']}
    checks['critic/challenge'] = modules['critic/challenge']['tests'](classify)
    checks['critic/no_minimum'] = modules['critic/no_minimum']['tests'](tally)
    assert all(type(n) is int and n>0 for n in checks.values())
    sample = read('Reference.json')
    assert sample['as_of_utc']=='2026-12-30T02:27:33Z' and sample['route']==['USDC','WSOL','USDC']
    ref = tally(sample['summary'])
    assert ref['quoted_gap']==158 and ref['minimum'] is ref['net'] is ref['after_cost_profit'] is None
    rows = trials(classify,modules['classify']['illustration'],modules['reversal/amounts']['amounts'])
    bound = modules['reversal/quoted']['example']()
    for row,limit in zip(rows,bound['reported_gross_only'],strict=True):
        assert limit['gas']==row['gas'] and limit['net_upper']==row['net']
        assert limit['shortfall_at_least']==row['shortfall']
    source = check_source(modules['policy'],modules['pipeline'],read('Candidate.json'),read('Detail.json'))
    proof = ['Reference.json','Initial-source.json','Monitor-additions.json','Candidate.json','Detail.json',
             'Plan.md','Clarification.md','Owners.json','verify.py',*(n+'.py' for n in names)]
    out = dict(task='PIP-462 / next',inputs={k:digest((HERE/k).read_bytes()) for k in proof},
               source=source,synthetic_checks=checks,reference=ref,
               hypothetical_candidate_cases=rows,conditional_upper_bound=bound,
               unit='Whole micro-USDC. Synthetic costs in microdollars with par conversion.',
               actual_minimum_known=False,actual_fees_known=False,verified_trades=0,
               candidate_receipts=0,live_authority=False)
    return pack(out)


def receipt():
    return pack({n:digest((HERE/n).read_bytes()) for n in
                 ['Review.md','Handoffs.md','critic/monitor.md','Result.json']})


if __name__=='__main__':
    data = build()
    assert data==(HERE/'Result.json').read_bytes()
    proof = receipt()
    assert proof==(HERE/'Release.json').read_bytes()
    print('PIP-462 follow-up verified',sum(json.loads(data)['synthetic_checks'].values()),
          'checks. Zero candidate receipts. Release SHA-256',digest(proof))
