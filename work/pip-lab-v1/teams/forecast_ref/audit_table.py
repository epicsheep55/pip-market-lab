"""Post-score transcription check of the exported decimal strings. No new model."""
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal as D, getcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CSV = ROOT / 'Reference.csv'
PAIRS = ('QQQ-SPY', 'GLD-SPY', 'XLE-SPY', 'NVDA-GOOGL')
METHODS = ('Plain', 'Local', 'Trend', 'Reverse', 'Equal', 'Panel', 'Flat')
getcontext().prec = 40


def audit():
    expected = json.loads((ROOT / 'Assessment.json').read_bytes())
    if hashlib.sha256(CSV.read_bytes()).hexdigest() != expected['csv_sha256']:
        raise ValueError('CSV byte mismatch')
    seen, outcomes, bounds, residuals = set(), {}, {}, defaultdict(list)
    calls, shapes, positive = Counter(), Counter(), Counter()
    errors = {m: [D(0)] * 5 for m in METHODS}
    previous = {pair: {m: [] for m in METHODS[:4]} for pair in PAIRS}
    with CSV.open(encoding='ascii', newline='') as stream:
        for row in csv.DictReader(stream):
            k, pair, method, mask = int(row['k']), row['pair'], row['method'], row['mask']
            key = k, pair, method
            if key in seen:
                raise ValueError('duplicate')
            seen.add(key)
            if mask not in ('00000', '10000', '11000', '11100', '11110', '11111'):
                raise ValueError('mask')
            if outcomes.setdefault((k, pair), mask) != mask:
                raise ValueError('inconsistent outcome')
            dates = row['open'], row['end']
            if bounds.setdefault(k, dates) != dates or dates[0] >= dates[1]:
                raise ValueError('unaligned dates')
            p = [D(row[f'p{i}']) for i in range(5)]
            squared = [(v-D(z))**2 for v, z in zip(p, mask, strict=True)]
            errors[method] = [x+y for x, y in zip(errors[method], squared)]
            residuals['loss'].append(abs(sum(squared)/5 - D(row['loss'])))
            residuals['center'].append(abs(squared[2] - D(row['center'])))
            if method in previous[pair]:
                previous[pair][method].append(sum(squared)/5)
            if method == 'Panel':
                scores = previous[pair]
                if any(len(series) != k-29 for series in scores.values()):
                    raise ValueError('order')
                # Deliberately calculate from the table that already has the current row.
                # Skip it explicitly. Verify all four mixture weights from decimal scores.
                strengths = [(-4 * sum(scores[m][-27:-1], D(0))).exp() for m in METHODS[:4]]
                for i, s in enumerate(strengths):
                    residuals['weight'].append(abs(s/sum(strengths) - D(row[f'w{i}'])))
                calls['tied' if p[2] == D('.5') else
                      'correct' if (p[2] > D('.5')) == (mask[2] == '1') else 'incorrect'] += 1
                shapes[mask] += 1
                positive[pair] += int(mask[2])
    if seen != {(k,p,m) for k in range(30,290) for p in PAIRS for m in METHODS}:
        raise ValueError('incomplete matrix')
    if any(bounds[k][1] != bounds[k+1][0] for k in range(30,289)):
        raise ValueError('disconnected spans')
    for m, total in errors.items():
        residuals['aggregate'].append(abs(sum(total)/5200 - D(str(expected['metrics'][m]['loss']))))
    if any(max(values) > D('1e-12') for values in residuals.values()):
        raise ValueError('arithmetic mismatch')
    return dict(script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                rows=len(seen), pair_dates=len(outcomes), unique_spans=len(set(bounds.values())),
                mask_frequency=shapes, actual_positive=positive, Panel_calls=calls,
                absolute_peak={k: str(max(v)) for k,v in residuals.items()},
                threshold_means={m: [float(s/1040) for s in scores] for m,scores in errors.items()})


if __name__ == '__main__':
    if sys.version_info[:2] != (3,12) or not (sys.flags.dont_write_bytecode and sys.flags.isolated
                                             and sys.flags.no_site):
        raise SystemExit('use Python 3.12 -B -I -S')
    data = (json.dumps(audit(), indent=2) + '\n').encode('ascii')
    target = ROOT / 'Audit.json'
    if target.exists():
        if target.read_bytes() != data:
            raise ValueError('retained audit mismatch')
    else:
        with target.open('xb') as out:
            out.write(data)
    print(data.decode('ascii'))
