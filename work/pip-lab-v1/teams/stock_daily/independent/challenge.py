"""Independent adversarial tests of the comparison itself. Only invented prices."""
from pathlib import Path
from copy import deepcopy
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify import *

SCOPE='ca51d86052cc007422c0522c41eedbc28099a9c160c9618843a22d9fcb8c9457'


def challenge():
    audit(SCOPE)
    invented = cases.sample(stop='2025-11-28')
    baseline = json.loads(encode(score(*table(invented, '2025-03-31'))))
    attacks = []
    good = {}
    for field, columns, key in [('instruments', SCAN, ('ticker',)),
                                ('months', MONTH, ('strategy','cost','period'))]:
        before = baseline[field]
        # Order independence is required. Comparisons use identities.
        good[field] = check(before, list(reversed(before)), columns, key)
        need(good[field]['checked'] == len(before) * len(columns), 'missing original comparisons')
        need(not good[field]['difference_at_most_1e_12'],'nonexact synthetic comparisons')
        changes = [('missing', before[1:]), ('duplicate', before+[before[-1]]),
                   ('duplicate replacing another', [before[-1]] + before[1:])]
        for c in columns:
            after = deepcopy(before)
            row = after[0]
            x = row[c]
            if x is None:
                row[c] = '0'
            elif type(x) is bool:
                row[c] = int(x)
            elif c in ('ticker','strategy','cost','period','signal_date','start','end'):
                row[c] += '!'
            else:
                row[c] = str(D(x)+D('2E-12'))
            changes.append(('bad '+c,after))
        for label, data in changes:
            try:
                check(before, data, columns, key)
            except ValueError:
                attacks.append(field+' '+label)
            else:
                raise ValueError('undetected '+field+' '+label)
    row = deepcopy(baseline['months'])
    row[0]['fees'] = str(D(row[0]['fees'])+D('1E-12'))
    tiny = check(baseline['months'],row,MONTH,('strategy','cost','period'))
    need(tiny['difference_at_most_1e_12'] == {'fees':1}, 'undisclosed tolerance')
    dates, values = table(invented,'2023-01-06')
    short = json.loads(encode(score(dates,values)))['instruments']
    bad = deepcopy(short)
    bad[0]['sma_200'] = '0'
    try:
        check(short,bad,SCAN,('ticker',))
    except ValueError:
        attacks.append('imputed zero for no history')
    else:
        raise ValueError('ignored null')
    dates, values = table(invented,'2025-03-31')
    base = snapshot(values)
    for symbol, seq in values.items():
        factor = F(10000001,3)
        mixed = dict(values)
        mixed[symbol] = tuple(factor*p for p in seq)
        metrics, counts = snapshot(mixed)
        need(counts == base[1], 'price scaling changed breadth')
        for original, modified in zip(base[0],metrics):
            for token in ('ticker','return_21_pct','return_63_pct','return_252_pct',
                          'drawdown_252_pct','excess_63_pp','above_sma_200'):
                need(original[token] == modified[token],'price scale changed '+token)
        trial = score(dates,mixed)
        need(trial['summary'] == score(dates,values)['summary'],'price scale changed economics')
    result = dict(scope=SCOPE, checker=digest(Path(__file__).read_bytes()),
                  synthetic=True, accepted=good, tolerance=tiny, caught=attacks,
                  symbols_scaled=len(values), scaled_windows=len(baseline['intervals']))
    print(len(attacks),'caught',save(ROOT/'Challenge.json',encode(result)))


if __name__ == '__main__':
    challenge()
