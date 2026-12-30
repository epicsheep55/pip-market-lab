"""One fixed rule on the local parent SOLUSDC tapes. Offline replay only."""
import hashlib
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import native as N

ORDER = ('dev', 'a', 'b', 'ab', 'dec')
NAME = 'Volatility-adjusted trend and reversal'
METHOD = ('At six-hour UTC marks use 30 daily log returns ending 24h earlier. '
          'Let s be their RMS and z their sum divided by s times sqrt(30). '
          'For z > 1, buy a daily log gain of at least s. For |z| <= 1, '
          'buy a daily log loss of at least s after a positive six hours. '
          'Otherwise hold cash. No entry for s=0 or latest turnover below $500.')
ASSUMPTIONS = ('Local Binance SOLUSDC five-minute bars. Each run starts with $8 including '
               '0.010 SOL. One long at a time, 10% of equity capped at $0.82 '
               'including temporary wrap and entry fee, $0.42 minimum input. '
               'A five-minute delay, 72h maximum, 12% stop and 18% target. '
               '10 bp per leg and 50,000 lamports per leg, temporary deposits returned. '
               'Stress deducts another 1% of sale proceeds. Net is USD realized '
               'after costs, excluding revaluation of idle gas.')
LIMITATIONS = ('Historical exchange bars do not establish quotes, fills, routing, '
               'account availability or live eligibility. The continuous run overlaps '
               'both blocks. December is short. Block resampling cannot establish '
               'durability or eliminate multiple-testing risk.')


def signal(q, t):
    """Return a trace for an eligible signal using strictly prior bars."""
    if q[t - N.S][4] < 500:
        return None
    past = [N.close6(q, t - d * N.D) for d in range(1, 32)]
    daily = [math.log(new / old) for new, old in zip(past, past[1:])]
    s = math.sqrt(math.fsum(x*x for x in daily) / 30)
    if s == 0:
        return None
    z = math.log(past[0] / past[-1]) / (s * math.sqrt(30))
    last = N.close6(q, t)
    r = math.log(last / past[0])
    six = math.log(last / N.close6(q, t - N.CH))
    if z > 1 and r >= s:
        leg = 'momentum'
    elif -1 <= z <= 1 and r <= -s and six > 0:
        leg = 'reversal'
    else:
        return None
    return dict(signal=t, leg=leg, rms=s, z=z, day=r, six=six)


def entries(q, lo, hi):
    N.ok(lo % N.CH == hi % N.CH == 0 and hi > lo + N.T + N.S, 'bounds')
    for k in range(lo - 31*N.D - N.S, hi, N.S):
        if k not in q:
            raise ValueError('missing bar ' + N.iso(k))
    return [row for t in range(lo, hi - N.T - N.S + 1, N.CH)
            if (row := signal(q, t)) is not None]


def replay(period):
    lo, hi = N.bounds(period)
    q = N.tape(period)
    signals = entries(q, lo, hi)
    ticks = [x['signal'] for x in signals]
    rows = {k: N.path(q, ticks, lo, hi, fee) for k, fee in N.CASES.items()}
    base = rows['primary']
    hold = N.path(q, [lo], lo, hi, N.CASES['primary'], benchmark=True)
    interval = N.ci(base['trades'], lo, hi)
    summary = dict(n=base['n'], wins=base['win'], net=base['net'],
                   stress=rows['stress']['net'], no_best=base['no_best'])
    audit = dict(start=lo, end_exclusive=hi, eligible=signals, cases=rows,
                 interval=interval, idle_net=0, hold=hold, score=N.score(rows))
    return summary, audit


def save(file, obj):
    content = (json.dumps(obj, allow_nan=False, indent=2) + '\n').encode()
    p = HERE / file
    if p.exists():
        N.ok(p.read_bytes() == content, 'result mismatch ' + file)
    else:
        with p.open('xb') as out:
            out.write(content)


def main():
    for name, digest in json.loads((HERE / 'freeze.json').read_bytes()).items():
        N.ok(hashlib.sha256((HERE / name).read_bytes()).hexdigest() == digest,
             'changed predeclared input ' + name)
    periods, ledger = {}, {}
    for key in ORDER:
        periods[key], ledger[key] = replay(key)
        print(key, periods[key], ledger[key]['interval'], flush=True)
    passed = (periods['dev']['n'] >= 20 and ledger['dev']['score'] > 0 and
              all(periods[k]['net'] > 0 for k in ('a', 'b')) and
              periods['ab']['n'] >= 20 and periods['ab']['net'] > 0 and
              periods['ab']['stress'] > 0 and periods['ab']['no_best'] > 0)
    save('ledger.json', ledger)
    save('summary.json', dict(name=NAME, method=METHOD, assumptions=ASSUMPTIONS,
                              limitations=LIMITATIONS, strategies_tested=1,
                              periods=periods, historical_screen_pass=passed))


if __name__ == '__main__':
    main()
