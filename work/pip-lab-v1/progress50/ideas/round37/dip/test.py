"""Opening labels in UTC. Calendar certificates and invented prices only."""
from datetime import UTC, datetime
from decimal import Decimal as D
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import sys

assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert __debug__ and sys.version_info[:2] == (3, 12)
lab = Path(__file__).resolve().parents[4]
H = 3600
ends = tuple(range(7, 146, 6))
labels = tuple(range(-168, 0))


def synthetic(packet):
    """Only invented A–G observations with review at hour zero."""
    if set(packet) != set('ABCDEFG'):
        raise ValueError('incomplete universe')
    up, counts = 0, {}
    for sym, rows in packet.items():
        if tuple(t for t, _ in rows) != labels:
            raise ValueError('missing, unordered or nonhistorical timestamp')
        if not all(isinstance(v, D) and v.is_finite() and v > 0 for _, v in rows):
            raise ValueError('invalid price')
        p = {t:Fraction(v) for t, v in rows}
        up += p[-1] > p[-25]
        if p[-1] < p[-7]:
            counts[sym] = sum(p[-k]*p[-7] <= p[-k-6]*p[-1] for k in ends)
    low = min(counts.values(), default=None)
    tied = [s for s in counts if counts[s] == low]
    return up, counts, tied[0] if up >= 4 and len(tied) == 1 else None


def fixture(up='BCDE', drops='A'):
    packet = {s:[(t, D(100)) for t in labels] for s in 'ABCDEFG'}
    for s in up:
        packet[s][-1] = (-1, D(101))
    for s in drops:
        packet[s][-1] = (-1, D(90))
    return packet


def challenge():
    names = []
    def check(label, ok):
        assert ok, label
        names.append(label)
    def invalid(label, packet):
        try:
            synthetic(packet)
        except ValueError:
            names.append(label)
        else:
            raise AssertionError(label)
    check('four advances and one decline', synthetic(fixture()) == (4, {'A':0}, 'A'))
    check('three advances, flats excluded, diagnostics retained',
          synthetic(fixture('BCD')) == (3, {'A':0}, None))
    check('no strict six-hour loss', synthetic(fixture(drops='')) == (4, {}, None))
    check('equal minimum abstains', synthetic(fixture(drops='AG')) == (4, {'A':0,'G':0}, None))
    p = fixture('BCD')
    p['A'][-25] = (-25, D(80))
    check('candidate counts toward four', synthetic(p)[::2] == (4, 'A'))
    p = fixture(drops='AG')
    p['A'][-151] = (-151, D(120))
    check('oldest comparison changes winner', synthetic(p) == (4, {'A':1,'G':0}, 'G'))
    p = fixture(drops='AG')
    p['A'][-7], p['A'][-1] = (-7, D(90)), (-1, D(81))
    check('equal earlier ratio counts', synthetic(p) == (4, {'A':1,'G':0}, 'G'))
    p['A'][-1] = (-1, D('80.99999999999999999999999999999'))
    check('no rounding on near equality', synthetic(p) == (4, {'A':0,'G':0}, None))
    p = fixture()
    p['A'][-152] = (-152, D(999))
    check('oldest 17 valid hours do not change rank', synthetic(p)[2] == 'A')
    p = fixture()
    p['A'].pop(0)
    invalid('missing oldest unused warmup hour', p)
    p = fixture()
    p['G'][-152] = (-152, D('NaN'))
    invalid('nonfinite close on noncandidate', p)
    p = fixture()
    p['C'][-7] = (-7, D(0))
    invalid('zero rejected', p)
    p = fixture()
    p['G'][-40] = p['G'][-41]
    invalid('duplicate replacing a required hour', p)
    p = fixture()
    p['A'][-1] = (0, D(95))
    invalid('current bar cannot replace previous', p)
    p = fixture()
    del p['G']
    invalid('seventh asset required', p)
    return names


def js(path, pin):
    f = lab/path
    assert f.resolve() == f and f.is_relative_to(lab) and f.stat().st_size < 100000
    raw = f.read_bytes()
    assert sha256(raw).hexdigest() == pin
    return json.loads(raw)


def stamp(t):
    return int(datetime.fromisoformat(t).replace(tzinfo=UTC).timestamp())


def iso(t):
    return datetime.fromtimestamp(t, UTC).strftime('%Y-%m-%dT%H:%MZ')


def audit():
    pre = '4ad2d402666ec7efb760da7bdc6ce9f7cf2171ad24c77411bbcd3607d97d160b'
    old = '8bb7ce93f1a3a9ba92cdd0c654639788245e2e28fbf3f2a5700fb7874a53386b'
    check = js('progress50/ideas/round25/dip/Checks.json', pre)
    clock = js('progress50/ideas/round27/dip/Timing.json', old)
    pins = check['sha256']
    def metadata(path):
        return js(path, pins[path])
    ku = metadata('teams/quantity_hold/Coverage.json')
    bn = metadata('progress50/transfer/Receipt.json')['extra_archive']
    bin0 = metadata('inputs/majors.json')
    bin1 = metadata('later_archive/Manifest.json')
    tickers = 'BNB BTC ETH SOL TAO XRP ZEC'.split()
    L, R, U = map(stamp, ('2025-08-01', '2026-08-01', '2026-12-01'))
    assert sorted(ku['series']) == tickers
    assert bn['symbols'] == bin0['symbols'] == [s+'USDT' for s in tickers]
    assert bin0['start'] == bn['first'] and bin0['end'] == R
    assert bin0['hours']*H == R-bn['first'] and bn['missing_bars'] == 0
    assert bin1['complete'] and bin1['hours'] == (U-R)//H*7 and bn['end_exclusive'] == U
    assert len(bin1['sources']) == 28 and all(z['bars'] == z['hours'] and
        z['inactive'] == z['missing'] == 0 for z in bin1['sources'])
    assert bn['total_bars'] == (U-bn['first'])//H*7
    for s in tickers:
        k = ku['series'][s]
        assert k['rows'] == k['valid'] == (ku['archive'][1]-ku['archive'][0])//H
        assert not k['invalid'] and not k['missing']
    assert len(ends) == 24 and ends[0] == 7 and ends[-1]+6 == 151
    spans = [(k+6, k) for k in (1, *ends)]
    assert all(a[0] == b[1] for a, b in zip(spans, spans[1:]))
    assert {t for i,j in spans for t in range(-i, -j)} == set(range(-151,-1))
    windows = {}
    for name, start in [('full', L), ('restart', R)]:
        warm = start-168*H
        assert max(ku['archive'][0], bn['first']) <= warm and min(ku['archive'][1],bn['end_exclusive']) >= U
        assert warm == check['windows'][name]['warmup_utc']
        reviews = range(start, U, 6*H)
        usable, late = [], []
        for d in reviews:
            hours = range(d-168*H, d, H)
            assert hours[0] >= warm and hours[-1]+H == d and len(hours) == 168
            assert all(d-k*H in hours for k in (1, 7, 25, *ends, *(k+6 for k in ends)))
            (usable if d+25*H < U else late).append(d)
        assert len(reviews) == clock['counts'][name]['complete_prior_windows']
        assert len(usable) == clock['counts'][name]['entry_and_day_fit']
        assert len(late) == 4 and usable[-1] == stamp('2026-11-29T18:00')
        windows[name] = dict(reviews=len(reviews), calendar_eligible=len(usable),
             first_label=iso(warm), first_decision=iso(start), oldest_ratio_start=iso(start-151*H),
             newest_label=iso(start-H), last_possible_review=iso(usable[-1]),
             last_entry=iso(usable[-1]+H), last_scheduled_sale=iso(usable[-1]+25*H),
             too_late_even_if_nominated=[iso(d) for d in late])
    return dict(preflight_sha256=pre, previous_timing_sha256=old, windows=windows,
                prior_end_lags=ends, oldest_lag=151, synthetic_checks=challenge())


if __name__ == '__main__':
    print(json.dumps(audit(), indent=2))
