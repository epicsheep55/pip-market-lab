"""Reproduce the sealed first cycle and released screen timing without any runtime imports."""
import json
from hashlib import sha256
from pathlib import Path
import runpy

BASE = Path(__file__).resolve().parent
K = runpy.run_path(str(BASE / 'clocks.py'))
OP = K['OP']
require = K['require']
SPECIALISTS = {
    'critic/audit.py': 'c50d154d57c9a9a6894a18bdcaeabaaea02d4739214d3c6c39a1d60f0891fb4e',
    'critic/collision.py': '0f1fab00360a8354b2eba45a857b514b1773d9857fa8974b1135376ef4287329',
    'stop_gap/audit.py': 'e6e09afffcf63530b4fb612ade6907ea4ef6fa926befd128e828dca0f3971e07',
    'stop_gap/edge.py': 'feb1e9ccb79c27a675c05026d36d98dfb6b7985cef8cb71e493adb8a1bbb96ba'
}


def preliminary():
    require(__debug__)
    first = K['first']()
    synthetic = K['synthetic']()
    audits = {}
    for script, pin in SPECIALISTS.items():
        require(sha256((BASE / script).read_bytes()).hexdigest() == pin)
        audits[script] = runpy.run_path(str(BASE / script))['check']()
    require(audits['critic/audit.py']['first_cycle'] == first['cycle'] == audits['stop_gap/audit.py']['cycle'])
    require(audits['critic/collision.py']['prior_pairs_still_fresh_at']['163'] == synthetic['multi_pair_limited'])
    require(audits['stop_gap/audit.py']['raw_expired_integer_tie'] == synthetic['stale_by_one_float_but_ms_equal'])
    # An independent exact search over the 1000 millisecond boundaries in one synthetic second.
    floor, ceil = K['floor'], K['ceil']
    count = 0
    for j in range(1000):
        ms = 1798600000000+j
        d = K['possible'](ms, floor)
        count += int(d[0] < K['possible'](ms, ceil)[1])
        for margin in (1,-2):
            state = K['compare'](d, K['possible'](ms-margin, ceil))
            require(state == ('current' if margin == 1 else 'expired'))
    require(count == audits['stop_gap/edge.py']['adjacent_float_ties'])
    return dict(specialists=audits, controls=synthetic, adjacent_ties_in_synthetic_second=count)


def packet():
    first = K['first']()
    start = first['cycle']
    pins, rows = {}, {}
    for i in range(start,start+12):
        path = OP / 'screens' / f'{i}.json'
        if not path.is_file():
            if i == start:
                rows[i] = K['extract'](dict(first, at=first['published'], row_counts={}))
            continue
        raw = path.read_bytes()
        pins[str(i)] = sha256(raw).hexdigest()
        receipt = json.loads(raw)
        if i == start:
            require(receipt['at'] == first['published'])
            for key in ('complete','fresh_until_ms','requested','candidates'):
                require(receipt['counts'][key] == first['counts'][key])
        rows[i] = K['extract'](receipt)
        require(rows[i]['i'] == i)
    records = K['batch'](rows, start)
    complete = [r for r in records if r['status']=='pair']
    def future(field):
        known = [r for r in complete if r[field] is not None]
        return dict(next_available=sum(r['complete'] for r in known),
                    still_current=[sum(r[field][j] for r in known) for j in (0,1)],
                    unknown_next=sum(r['complete'] for r in complete if r[field] is None))
    return dict(first_cycle=start, missing=[r['cycle'] for r in records if r['status']=='missing'],
                screen_sha256=pins, screens=len(pins), pair_cycles=len(complete),
                pairs=sum(r['complete'] for r in complete),
                fresh_rows=sum(r['observed_fresh_rows'] for r in complete),
                conflicting_or_incomplete=[r['cycle'] for r in complete if not r['fully_linked']],
                next_publication=future('next_publication'), next_read=future('next_read'),
                records=records, authority=False)


def corrections():
    pins = {
        'Initial.txt':'71fe2747ae59f1904b457f5d4e5be662850165ebff97939567acffd670be3396',
        'clocks.py':'18708125b438e1826106a09907ab6900262d9013bc61fb81f65bd19c81fba9ee',
        'stop_gap/tolerance.py':'f04c233234fcf4dde7aeeccb689fd936de75a1999861f58761f052c1ee4d9eb7',
        'critic/bounds.py':'c4d5334465eccf24262c5c75d7db79c0c47d056ce7a9c02e8276ba75f98f1310'
    }
    for name, pin in pins.items():
        require(sha256((BASE / name).read_bytes()).hexdigest() == pin)
    return {'tolerance':runpy.run_path(str(BASE / 'stop_gap/tolerance.py'))['check'](),
            'challenge':runpy.run_path(str(BASE / 'critic/bounds.py'))['check']()}


if __name__ == '__main__':
    require(preliminary() == json.loads((BASE/'Controls.json').read_bytes()))
    require(corrections() == json.loads((BASE/'Corrections.json').read_bytes()))
    outcome = packet()
    require(outcome == json.loads((BASE/'Result.json').read_bytes()))
    final = runpy.run_path(str(BASE/'stages.py'))['final_checks']()
    require(json.loads(json.dumps(final)) == json.loads((BASE/'Stages.json').read_bytes()))
    print('Verified', outcome['screens'], 'screen receipts and', outcome['pairs'], 'recorded pairs.')
