"""Independent share-unit replication of the critic's post hoc five-year extension."""
import json
import sys
import statistics
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare import REVIEW, records, verified
from study import HERE, PAIRS, load_engine, candidates, freeze, read, sha, require, pack


def reconcile():
    verified()
    record = read(REVIEW / 'Followup.json')
    for file, digest in json.loads(record)['hashes'].items():
        require(sha(read(REVIEW / file)) == digest, f'follow-up change {file}')
    engine = load_engine()
    _, spans, _ = engine.price_history()
    plans, _ = candidates(spans, engine.signals(spans))
    keys = PAIRS + ('prior', 'spy', 'qqq', 'equal')
    cases = { (key, cost, year): engine.run(spans[13:], plans, key, cost, 'retain', 12*(year-2016), 60)[0]
              for key in keys for cost in ('standard', 'stress') for year in range(2016, 2022) }
    errors = {'cash': 0, 'drawdown': 0}
    seen = set()
    for row in records('FiveYearPaths', REVIEW):
        idx = row['key'], row['cost'], int(row['start'][:4])
        require(idx not in seen and row['start'].endswith('-01') and row['months'] == '60', 'dates')
        seen.add(idx)
        for field in errors:
            errors[field] = max(errors[field], abs(cases[idx][field] - float(row[field])))
    require(seen == cases.keys() and len(seen) == 384 and errors['cash'] < 1e-5 and errors['drawdown'] < 1e-8,
            'replication failure')
    scores = {}
    windows = set()
    for row in records('FiveYears', REVIEW):
        cost = row['cost']
        y = int(row['start'])
        require(int(row['end']) == y+4 and (cost, y) not in windows, 'duplicate')
        windows.add((cost, y))
        cash = {key: cases[key, cost, y]['cash'] for key in keys}
        selected = '+'.join(sorted(set(plans['prior'][12*(y-2016)]) - {'SPY'}))
        ordered = sorted(PAIRS, key=lambda k: -cash[k])
        avg = statistics.fmean(cash[k] for k in PAIRS)
        require(selected == row['selected'] and ordered.index(selected)+1 == int(row['rank']), 'ranking')
        require(abs(cash[selected]-float(row['cash'])) < 1e-5, 'selected balance')
        for k in ('lottery', 'equal', 'prior', 'spy', 'qqq'):
            other = avg if k == 'lottery' else cash[k]
            require(abs(other-float(row[k])) < 1e-5, 'control balance')
            tally = scores.setdefault(cost, {})
            tally[k] = tally.get(k, 0) + int(cash[selected] > other)
    require(len(windows) == 12 and all(scores[k] == json.loads(record)[k] for k in scores), 'win rate')
    result = dict(challenge=sha(record), check=sha(read(HERE / 'followup.py')), comparisons=len(windows),
                  runs=len(cases), maximum_errors=errors, wins=scores)
    print(freeze(HERE/'MatchFollowup.json', pack(result)), result)


if __name__ == '__main__':
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,
            '3.12 -B -I -S')
    reconcile()
