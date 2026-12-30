"""Read-only cross-check of randomized ledgers and the two reported cohorts."""
from collections import Counter
from datetime import datetime, timezone
import csv
import hashlib
import json
from pathlib import Path
from statistics import mean, median

import shadow as s

n = s.n
HERE = Path(__file__).resolve().parent


def key(t):
    d = datetime.fromtimestamp(t, timezone.utc)
    return d.year, d.month, d.hour


def check():
    lo, hi = n.bounds('ab')
    q = n.tape('ab')
    summary = json.loads((HERE / 'summary.json').read_bytes())
    assert summary['plan_sha256'] == hashlib.sha256((HERE / 'freeze.json').read_bytes()).hexdigest()
    assert s.sources() == json.loads((HERE / 'freeze.json').read_bytes())['hashes']
    assert summary['samples'] == 2000
    for name, data in summary['strategies'].items():
        path = HERE / data['csv']
        assert hashlib.sha256(path.read_bytes()).hexdigest() == data['csv_sha256']
        channel = name == s.CHANNEL
        actual = (n.read('teams/trend/ledger.json')['ab'] if channel else
                  n.read('native-ab.json')['trials'][0])
        counts = Counter(key(x['signal']) for x in actual['primary']['trades'])
        with path.open(encoding='utf-8', newline='') as f:
            rows = list(csv.DictReader(f))
        seen = set()
        n_checks = 0
        for r in rows:
            idx = int(r['draw'])
            assert idx not in seen and 0 < idx <= data['attempts']
            seen.add(idx)
            assert int(r['unrestricted']) == (idx <= summary['samples'])
            assert int(r['matched']) == (int(r['fills']) == sum(counts.values()))
            dates = [int(t) for t in r['dates'].split()]
            assert sorted(set(dates)) == dates
            assert Counter(map(key, dates)) == counts
            for t in dates:
                assert lo <= t < hi and t % n.CH == 0 and q[t-n.S][4] >= 500
                if channel:
                    prior = [q[t - i*n.CH - n.S][3] for i in range(1, 41)]
                    assert q[t - n.S][3] >= min(prior)
                else:
                    assert t + n.S + n.T <= hi
            n_checks += len(dates)
        assert data['attempts'] in seen or data['shortfall'] > 0
        assert data['attempts'] == data['rejected'] + data['matched_count']
        assert data['shortfall'] == 0
        for group in ('unrestricted', 'matched'):
            cohort = [r for r in rows if int(r[group])]
            exp = data[group]
            assert len(cohort) == exp['schedules'] == 2000
            assert exp['unique_schedules'] == len(set(r['dates'] for r in cohort))
            assert exp['primary_count_distribution'] == dict(Counter(r['fills'] for r in cohort))
            assert exp['stress_count_distribution'] == dict(Counter(r['stress_fills'] for r in cohort))
            for k in ('net', 'stress', 'no_best'):
                amounts = sorted(float(r[k]) for r in cohort)
                dollar = actual['stress']['net'] if k == 'stress' else actual['primary'][k]
                rec = exp[k]
                assert rec['observed'] == dollar
                assert rec['count_ge_observed'] == sum(x + 1e-12 >= dollar for x in amounts)
                assert rec['share_ge_observed'] == rec['count_ge_observed'] / 2000
                assert rec['positive'] == sum(x > 0 for x in amounts)
                assert rec['positive_fraction'] == rec['positive'] / 2000
                assert rec['mean'] == mean(amounts)
                assert rec['median'] == median(amounts)
                assert rec['p05'] == amounts[99] and rec['p95'] == amounts[1899]
        print(name, len(rows), 'logged schedules,', n_checks, 'dates checked, both cohorts reconciled')


if __name__ == '__main__':
    check()
