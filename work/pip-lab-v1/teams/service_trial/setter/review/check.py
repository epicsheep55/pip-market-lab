"""PIP-305. Independent offline review. No solver imports or writes to trial files."""
import csv
import hashlib
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

here = Path(__file__).resolve().parent
setter, trial = here.parent, here.parent.parent
solver = trial / 'solver/solve.py'
assert sys.version_info[:2] == (3, 12) and not sys.flags.optimize


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unique(pairs):
    assert len(pairs) == len(dict(pairs))
    return dict(pairs)


def load(path):
    return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique)


def same(left, right):
    def canonical(value):
        return json.dumps(value, sort_keys=True, allow_nan=False)
    assert canonical(left) == canonical(right)


lock = load(setter / 'Lock.json')
receipt = load(trial / 'receipts/03-solution.json')
assert datetime.fromisoformat(lock['frozen_utc']) < datetime.fromisoformat(receipt['received_utc'])


def integrity():
    for folder, manifest in [(setter, lock), (trial, receipt)]:
        for name, expected in manifest['sha256'].items():
            assert digest(folder / name) == expected, name
            if name.startswith('questions/'):
                assert digest(trial / 'buyer' / Path(name).name) == expected


def run(folder):
    integrity()
    result = subprocess.run([sys.executable, '-B', str(solver), str(folder)], cwd=here,
                            check=True, capture_output=True, text=True, timeout=10)
    assert not result.stderr
    return json.loads(result.stdout, object_pairs_hook=unique)


def rows(folder, stem):
    with (folder / (stem + '.csv')).open(encoding='utf-8', newline='') as stream:
        return list(csv.DictReader(stream))


def independent(folder):
    # Reconstruct the old figure as an adjustment to the signed daily collections.
    answers, checks = {}, {}
    for report in rows(folder, 'reports'):
        shop = report['shop']
        ev = [r for r in rows(folder, 'events') if r['shop'] == shop]
        controls = sorted((r['date'], int(r['collected_cents']))
                          for r in rows(folder, 'register') if r['shop'] == shop)
        built = []
        tax = pending = refunds = extra_discount = 0
        for r in ev:
            units, price, discount, embedded = (int(r[k]) for k in
                ['units', 'unit_cents', 'discount_cents', 'tax_cents'])
            line = price * units - discount
            if r['type'] == 'Pending':
                pending += line
                built.append((r['date'], 0))
                continue
            if r['type'] == 'Refund':
                refunds += line
                line, embedded, discount = -line, -embedded, -discount
            built.append((r['date'], line))
            tax += embedded
            extra_discount += (units - 1) * discount
        dates = sorted({day for day, _ in built})
        daily = [(day, sum(v for d, v in built if d == day)) for day in dates]
        gross = sum(v for _, v in built)
        old = gross + {'unsigned': pending + 2 * refunds, 'per_unit': -extra_discount,
                       'add_tax': tax}[report['old_rule']]
        assert old == int(report['reported_cents'])
        duplicate = len({r['event_id'] for r in ev}) != len(ev)
        policy = report['tax_policy']
        reason = ('duplicate_id' if duplicate else 'register_mismatch' if daily != controls
                  else 'tax_policy_needed' if policy == 'undecided' else 'ok')
        sales = gross - tax * (policy == 'exclude') if reason == 'ok' else None
        answers[shop] = dict(status='release' if reason == 'ok' else 'hold',
                             reason=reason, sales_cents=sales,
                             overstatement_cents=None if sales is None else old - sales)
        checks[shop] = dict(rows=len(ev), duplicate=duplicate, days=len(dates),
                            daily_match=(daily == controls), old_reproduced=True)
    return answers, checks


evidence = dict(solver_sha256=digest(solver), frozen_files=len(lock['sha256']),
                solution_files=len(receipt['sha256']), buyer_copies=4, scored={})
for name, folder in [('questions', trial / 'buyer'), ('retest', setter / 'retest')]:
    actual = run(folder)
    key = load(setter / 'key' / (name + '.json'))
    rebuilt, checks = independent(folder)
    same(rebuilt, key)
    same(actual, key)
    evidence['scored'][name] = dict(three_way_agreement=True, actual=actual, checks=checks)

# Separate from scored work. Verify the buyer's one-field retest, then challenge coverage.
for probe in ['buyer_instruction', 'post_hoc_missing_shop']:
    copy = here / probe
    copy.mkdir(exist_ok=True)
    for stem in ['reports', 'events', 'register']:
        data = rows(trial / 'buyer', stem)
        if probe == 'buyer_instruction' and stem == 'reports':
            next(r for r in data if r['shop'] == 'Kite')['tax_policy'] = 'include'
        if probe == 'post_hoc_missing_shop' and stem != 'reports':
            data = [r for r in data if r['shop'] != 'Reed']
        with (copy / (stem + '.csv')).open('w', encoding='utf-8', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(data[0]), lineterminator='\n')
            writer.writeheader()
            writer.writerows(data)
    output = run(copy)
    changed = [k for k, v in evidence['scored']['questions']['actual'].items() if v != output[k]]
    if probe == 'buyer_instruction':
        assert changed == ['Kite']
        same(output['Kite'], dict(status='release', reason='ok',
                                  sales_cents=2530, overstatement_cents=230))
    else:
        assert changed == ['Reed']
        same(output['Reed'], dict(status='release', reason='ok',
                                  sales_cents=0, overstatement_cents=4950))
    evidence[probe] = dict(scored=False, changed=changed, observed=output[changed[0]])
integrity()
print(json.dumps(evidence, indent=2, sort_keys=True))
