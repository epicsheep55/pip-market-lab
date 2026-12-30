"""Synthetic-only direction tests and inherited clock checks. No market data imports."""
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import json
import sys

assert __debug__ and sys.version_info[:2] == (3, 12)
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
IDEAS = Path(__file__).resolve().parents[2]
PINS = {
    'round37/Plan.md':'819693394e32e5f353533e872a59458520f0894d910c050e5816bb36ce1bc1e5',
    'round41/Plan.md':'5c85e89e50a1d95083d6e8fc3e1e5d80c92645cfc5b0d53e322fbafe5364d0fd',
    'round41/dip/Timing.json':'6d06e3e79555d9d45bfdf798492369979223b0cc78e7c918b9d12e53a5eacd77',
    'round37/dip/Timing.json':'0012899300c2325c80e62299193e094e797eb962d25dd10d90aba53e094c7d41',
    'round27/dip/Timing.json':'8bb7ce93f1a3a9ba92cdd0c654639788245e2e28fbf3f2a5700fb7874a53386b',
}
ASSETS = 'ABCDEFG'
TR = tuple((t-1,t) for t in range(-24,0))


def inherited():
    saved = {}
    for k,v in PINS.items():
        path = IDEAS/k
        assert path.resolve() == path and path.is_relative_to(IDEAS)
        raw = path.read_bytes()
        assert sha256(raw).hexdigest() == v
        if k.endswith('.json'):
            saved[k] = json.loads(raw)
    prior = saved['round41/dip/Timing.json']
    for k,v in prior['prior_sha256'].items():
        assert PINS[k] == v
    previous = saved['round37/dip/Timing.json']['windows']
    old = saved['round27/dip/Timing.json']
    hour = timedelta(hours=1)
    end = datetime(2026,12,1,tzinfo=UTC)
    assert datetime.fromisoformat(old['first_kucoin_received_utc']) > end
    assert datetime.fromisoformat(old['binance_archive_check_utc']) > end
    result = {}
    for name, year in [('full',2025),('restart',2026)]:
        ref = prior['timing'][name]
        other = previous[name]
        start = datetime(year,8,1,tzinfo=UTC)
        assert start-168*hour == datetime.fromisoformat(other['first_label'])
        assert start-25*hour == datetime.fromisoformat(ref['first_ratio_denominator'])
        days = (end-start).days
        grid = [start+h*hour for h in range(0,days*24,6)]
        allowed = [d for d in grid if d+25*hour < end]
        assert len(grid) == ref['reviews'] == old['counts'][name]['complete_prior_windows']
        assert len(allowed) == ref['calendar_only'] == len(grid)-4
        assert allowed[-1] == datetime.fromisoformat(ref['last_possible_review'])
        assert all(d.day == 30 and d.month == 11 for d in grid[-4:])
        assert all(d-hour < d < d+hour < d+25*hour < end for d in allowed)
        result[name] = dict(reviews=len(grid), horizon_permits=len(allowed),
                            first_history_label=(start-168*hour).isoformat(),
                            first_comparison_from=(start-25*hour).isoformat(),
                            last_completed_label=(start-hour).isoformat(),
                            first_possible_entry=(start+hour).isoformat(),
                            last_review_with_room=allowed[-1].isoformat(),
                            last_possible_entry=(allowed[-1]+hour).isoformat(),
                            last_possible_expiry=(allowed[-1]+25*hour).isoformat())
    return result


def fixture():
    return {(s,t):D(100) for s in ASSETS for t in range(-168,0)}


def synthetic(prices):
    panel = {}
    for t in range(-168,0):
        panel[t] = {}
        for s in ASSETS:
            v = prices.get((s,t))
            if not isinstance(v,D) or not v.is_finite() or v <= 0:
                raise ValueError('withhold')
            panel[t][s] = v
    rising = sum(panel[-1][s] > panel[-25][s] for s in ASSETS)
    points = dict.fromkeys(ASSETS,0)
    qualifying = []
    for a,b in TR:
        if sum(panel[b][s] < panel[a][s] for s in ASSETS) >= 4:
            qualifying.append((a,b))
            for s in ASSETS:
                points[s] += panel[b][s] > panel[a][s]
    high = max(points.values())
    best = [s for s in ASSETS if points[s] == high]
    pick = best[0] if rising >= 4 and high > 0 and len(best) == 1 else None
    return pick, rising, qualifying, points


def gate(pick, previous_exit, end, prior_pass=True, opening_pass=True):
    if not pick:
        return 'blank'
    if previous_exit >= 0:
        return 'busy'
    if 25 >= end:
        return 'late'
    if not prior_pass:
        return 'close refusal'
    return pick if opening_pass else 'open refusal'


def tests():
    cases = []
    def prove(label, ok):
        assert ok, label
        cases.append(label)
    prove('24 contiguous transitions from 25 labels',
          len(TR) == 24 and TR[0] == (-25,-24) and TR[-1] == (-2,-1)
          and all(a[1] == b[0] for a,b in zip(TR,TR[1:])))
    first = fixture()
    first['A',-24] = D(101)
    for s in 'BCDE':
        first[s,-24],first[s,-1] = D(99), D(101)
    pick, n, transitions, counts = synthetic(first)
    prove('first comparison included, winner flat over the day',
          pick == 'A' and n == 4 and transitions == [(-25,-24)] and counts['A'] == 1)
    last = fixture()
    for s in 'BCDE':
        last[s,-2] = D(103)
    for s in 'ABCD':
        last[s,-1] = D(101)
    pick, n, transitions, counts = synthetic(last)
    prove('last comparison included', pick == 'A' and n == 4 and transitions == [(-2,-1)])
    prove('flat peers earn no points', counts['F'] == counts['G'] == 0)
    prove('a tie blocks the ranking', synthetic({**last, ('G',-1):D(101)})[0] is None)
    prove('three strict declines plus a flat do not qualify',
          synthetic({**last, ('E',-2):D(100)})[2] == [])
    no_gain = synthetic({**last, ('A',-2):D(101)})
    prove('four falling, zero rising abstains despite daily breadth',
          no_gain[:3] == (None, 4, [(-2,-1)]))
    prove('all seven tie at zero',list(no_gain[3].values()) == [0]*7)
    weak = synthetic({**last, ('A',-25):D(101)})
    prove('three daily risers suppress a unique leader', weak[0] is None and weak[1] == 3 and weak[3]['A'] == 1)
    outside = {**last, **{(s,-26):D(150) for s in 'ABCD'}, ('G',-26):D(50)}
    prove('no earlier transition enters score', synthetic(outside) == synthetic(last))
    future = {**first, **{(s,0):D(50) for s in 'BCDE'}, ('F',0):D(140), ('A',1):D(1)}
    prove('D and D+1 cannot change nomination', synthetic(future) == synthetic(first))
    for label, key, v in [('missing old warmup',('B',-168),None), ('zero',('A',-26),D(0)),
                          ('missing final label',('G',-1),None), ('invalid interior',('G',-44),D('NaN'))]:
        bad = dict(future)
        if v is None:
            del bad[key]
        else:
            bad[key] = v
        try:
            synthetic(bad)
        except ValueError:
            cases.append(label+' withholds')
        else:
            raise AssertionError(label)
    arrivals = {key:(key[1]+1)*3600 for key in last}
    for delay,at_d,before_entry in [(0,True,True),(1,False,True),(3601,False,False)]:
        latest = max({**arrivals,('E',-1):delay}.values())
        prove(f'last packet delayed {delay} seconds', (latest <= 0) == at_d and (latest < 3600) == before_entry)
    prove('prior sale at review prevents re-entry',gate('A',0,26) == 'busy')
    prove('cutoff equality blocked',gate('A',-1,25) == 'late')
    prove('one extra hour suffices',gate('A',-1,26) == 'A')
    prove('prior-close failure cannot replace winner',gate('A',-1,26,False) == 'close refusal')
    prove('opening refusal cannot replace winner',gate('A',-1,26,True,False) == 'open refusal')
    return cases


if __name__ == '__main__':
    print(json.dumps(dict(prior_sha256=PINS, timing=inherited(), synthetic=tests()),indent=2))
