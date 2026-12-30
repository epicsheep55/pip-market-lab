"""Compare scheduling after the same age or depth boundary, using isolated test data."""
from dataclasses import replace
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
SCOPE = runpy.run_path(str(HERE.parent / 'critic/scope/check.py'))
NOW = SCOPE['NOW']


def check():
    original, revised = SCOPE['setup']()
    proposed = (HERE/'data/review_memory.py').read_text(encoding='utf-8')
    alternate = SCOPE['FINAL']['shape'](SCOPE['ROOT'], proposed)
    assert (alternate['MIN_DEPTH'], alternate['MIN_AGE_MINUTES']) == (25_000, 10)
    results = {}
    for label, age, depth in [('age', 9, 50_000), ('depth', 60, 24_999),
                              ('minimum', 10, 25_000), ('qualified', 60, 50_000)]:
        histories = [{}, {}, {}]
        for elapsed in (0,30):
            at = NOW-60+elapsed
            token, entry = SCOPE['row'](revised, at, age+elapsed/60, depth)
            for ops, history in zip((original,revised,alternate),histories,strict=True):
                ops['remember'](history,entry,at)
        # Rotation reads only current discovery fields and does not grant a vote.
        target = replace(token, observed_at=NOW, age_minutes=age+1, liquidity_usd=max(25_000,depth))
        peers = [replace(target,mint=f'r{i}',pair=f'q{i}') for i in range(3)]
        results[label] = [revised['_rotate']([target,*peers],3,h,(),NOW)[1] for h in histories]
    assert results == dict(age=[1,0,1], depth=[1,0,1], minimum=[1,0,0], qualified=[1,0,0])
    return results


if __name__ == '__main__':
    print(check())
