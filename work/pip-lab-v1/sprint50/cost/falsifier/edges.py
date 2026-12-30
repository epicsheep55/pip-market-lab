"""Audit the separate valuation study from its sealed JSON and original predicates."""
from fractions import Fraction as F
from hashlib import sha256
import json
from math import ceil, floor
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / 'sensitivity/v2/Results.json'
PIN = '7a8d7366c06749118c49d90fb2e0dca48992682514a221681028f4cdc47e1144'


def options(q, method):
    # Enumerate nearby outputs and apply each validator's integer inequalities.
    b = {'Order': 74, 'Build': 75}[method]
    r = q * (10000 - b)
    choices = range(max(1, r // 10000 - 1), min(q, r // 10000 + 2) + 1)
    if method == 'Build':
        return [x for x in choices if 0 <= 10000 * x - r < 10000]
    return [x for x in choices if abs(10000 * x - r) < 10000 and 10000 * x >= q * 9925]


def verify():
    assert __debug__ and sys.version_info[:2] == (3, 12)
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    raw = SOURCE.read_bytes()
    assert sha256(raw).hexdigest() == PIN
    data = json.loads(raw)
    assert data['authority'] is False and data['qualifying_sales'] == data['market_observations'] == 0
    for name, digest in data['sources_sha256'].items():
        assert sha256((HERE.parents[2] / name).read_bytes()).hexdigest() == digest, name
    assert data['script_sha256'] == sha256(SOURCE.with_name('check.py').read_bytes()).hexdigest()
    counts = dict(gross_minima=0, nominal_edges=0, precision_rows=0, native_sizes=0)
    for label, case in data['cases'].items():
        p = int(label)
        assert case['cap_micro_usd'] == (620000 if p == 500000 else 800000)
        gross = case['gross_minimum_targets']
        assert set(gross) == {'0.995', '1', '1.005'}
        for rate, timings in gross.items():
            for timing, modes in timings.items():
                paid = p * (max(F(rate), 1) if timing == 'same_mark_both_legs' else 1)
                credit = min(F(rate), 1)
                for mode, rows in modes.items():
                    fees = {'ceiling': 6000, 'reference': 40000}[mode]
                    needed = {'recover95_no_setup': F(19, 20) * paid + fees,
                              'restore_no_setup': paid + fees,
                              'restore_one_locked': paid + fees + F(90537, 2)}
                    assert set(needed) == set(rows)
                    for kind, target in rows.items():
                        assert (target - 1) * credit < needed[kind] <= target * credit
                        counts['gross_minima'] += 1
        for method, details in case['methods'].items():
            for mode, rows in details['par_nominal_sale_targets'].items():
                for k, variants in rows.items():
                    t = gross['1']['same_mark_both_legs'][mode][k]
                    for key, agg in [('best', max), ('conservative', min)]:
                        n = variants[key]
                        assert agg(options(n - 1, method)) < t <= agg(options(n, method))
                        counts['nominal_edges'] += 1
            observed = []
            for i, row in enumerate(details['precision_sweep']):
                assert row['token_decimals'] == i
                q = p * (10 ** i) // 1000000
                assert q == row['nominal_tokens']
                counts['precision_rows'] += 1
                if not q:
                    assert row['hold'] == 'zero_lot'
                    continue
                lots = options(q, method)
                assert lots == [entry['buy_min'] for entry in row['lots']]
                values = []
                for entry in row['lots']:
                    assert entry['sold'] == entry['buy_min']
                    n = entry['sold'] * 1000000 // (10 ** i)
                    assert n == entry['sale_nominal']
                    candidates = options(n, method)
                    assert [min(candidates), max(candidates)] == entry['sale_min_range']
                    values.extend(candidates)
                assert [min(values), max(values)] == row['min_return_range']
                assert row['max_equal_fee_each_for_95_micro_usd'] == (min(values) - p * 95 // 100) // 2
                if i == 6:
                    assert row['min_return_range'] == details['par_six_decimal_min_range']
                observed.extend(values)
            assert (min(observed), max(observed)) == (details['par_worst_of_sweep'], details['par_best_of_sweep'])
    for row in data['native_size_checks']:
        r, p = F(row['mark']), row['amount']
        minimum = ceil(400000 / min(1, r))
        assert minimum * max(1, r) + 303000 <= 800000
        raw = max(minimum, floor(p / r))
        assert raw * max(1, r) + 93537 <= 800000
        assert raw == row['planned_raw'] and (raw != p) == row['fresh_pair_required']
        counts['native_sizes'] += 1
    assert tuple(counts.values()) == (108, 60, 50, 14)
    return dict(result='matched', source_sha256=PIN, counts=counts, authority=False, evidence_credit=0)


if __name__ == '__main__':
    output = HERE / 'Edges.json'
    data = json.dumps(verify(), indent=2) + '\n'
    if sys.argv[1:] == ['write']:
        with output.open('x', encoding='utf-8', newline='\n') as f:
            f.write(data)
    else:
        assert sys.argv[1:] == [] and output.read_bytes() == data.encode()
    print(data)
