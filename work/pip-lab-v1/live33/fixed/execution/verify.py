"""Read-only comparison of synthetic Build checks. No runtime, network or order code."""
from hashlib import sha256
from pathlib import Path
import json
import runpy

ROOT = Path(__file__).resolve().parent
PINS = {
    'fixture.py':'e31c5b4a952da0fee20538d9a52b2341720a4a564aa652a38c8f230416ec4e10',
    'stop_gap/audit.py':'7d61822ae7efd146f77c2a4e03e3a4c997e4e89e4154e847b9e4c535270871e0',
    'critic/audit.py':'e782e26e4020bad7c81d2fac81e920823b47bb4b8b3e04889f3fd5a7bf1b41c4',
    'stop_gap/cross.py':'1ba3d644699b15ad77d0b05c1644b7c6bbd0c85e580403f52ecb67ee333464f3',
    'critic/cross.py':'8e18ccabb9fac5093d5db8df616cdc092eb8876c608e05dae49749208f4f0af7'
}


def pricing(run):
    cases = {}
    for side, raw in (('entry',500000),('exit',496250)):
        low = (97*raw+99)//100
        smallest = (low-1)*10000//9925+1
        largest = (103*raw)//100
        tests = []
        for expected, passable in ((smallest-1,False),(smallest,True),(largest,True),(largest+1,False)):
            m = (9925*expected+9999)//10000
            def edit(leg, row):
                if leg == side:
                    row['outAmount'] = str(expected)
                    row['otherAmountThreshold'] = str(m)
                    row['routePlan'][0]['swapInfo']['outAmount'] = str(expected)
            rec = run(edit=edit)
            assert rec['full'] == passable
            if passable:
                assert rec['exit']['input'] == rec['observed_inputs'][1] == rec['entry']['minimum']
                assert rec[side]['minimum'] == m
            else:
                assert rec['reason'] == side+' preview outside the 3% market price limit'
                assert len(rec['observed_inputs']) == (1 if side=='entry' else 2)
            tests.append([expected,m,passable])
        cases[side] = tests
    return dict(columns=['expected','minimum','full_synthetic_pair'], bounds=cases)


def check():
    if not __debug__:
        raise RuntimeError('assertions required')
    for f,h in PINS.items():
        assert sha256((ROOT/f).read_bytes()).hexdigest() == h
    kit = runpy.run_path(str(ROOT/'fixture.py'))
    run = kit['run']
    examples = kit['check']()
    pair = examples['pair']
    assert pair['observed_inputs'] == [500000,496250] and pair['exit']['minimum'] == 492529
    assert pair['sent'] == [1000,1002.1] and pair['finished'] == 1002.2
    assert all(v['synthetic'] and v['decoder_stub'] and not v['authority'] for v in examples.values())
    before = (dict(rate=None), dict(rate=1.006), dict(rate=.994), dict(rate=True),
              dict(decimals=None), dict(decimals=6.0), dict(decimals=True), dict(decimals=19),
              dict(price=None), dict(price=0), dict(price=float('nan')))
    for item in before:
        row = run(**item)
        assert not row['sent'] and not row['full'] and 'missing verified units' in row['reason']
    for rate in (.995,1.005):
        assert run(rate=rate)['full']
    mismatch = run(price=1.04)
    assert mismatch['sent'] == [1000] and not mismatch['full']
    checks = {p:runpy.run_path(str(ROOT/p))['check']() for p in PINS if '/' in p}
    assert checks['critic/audit.py']['sale_minimum'] == pair['exit']['minimum']
    assert checks['stop_gap/audit.py']['requested_raw'] == pair['observed_inputs']
    return dict(synthetic=True, real_requests=0, observed_provider_pairs=0, authority=False,
                examples=examples, invalid_inputs_stopped_before_request=len(before),
                price_limits=pricing(run), independent=checks)


if __name__ == '__main__':
    assert check() == json.loads((ROOT/'Result.json').read_bytes())
    print('Verified synthetic Build pair, refusals and pricing, freshness and quantity boundaries.')
