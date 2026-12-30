"""Clock proof from existing timing receipts and invented A-G closes only."""
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import json
import sys

assert __debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
assert sys.version_info[:2] == (3, 12)
IDEAS = Path(__file__).resolve().parents[2]
PINS = {
    'round37/Plan.md':'819693394e32e5f353533e872a59458520f0894d910c050e5816bb36ce1bc1e5',
    'round37/dip/Timing.json':'0012899300c2325c80e62299193e094e797eb962d25dd10d90aba53e094c7d41',
    'round27/dip/Timing.json':'8bb7ce93f1a3a9ba92cdd0c654639788245e2e28fbf3f2a5700fb7874a53386b',
}


def clocks():
    records = {}
    for name, digest in PINS.items():
        path = IDEAS/name
        assert path.resolve() == path and path.is_relative_to(IDEAS)
        raw = path.read_bytes()
        assert sha256(raw).hexdigest() == digest
        if name.endswith('.json'):
            records[name] = json.loads(raw)
    old = records['round37/dip/Timing.json']
    times = records['round27/dip/Timing.json']
    assert old['previous_timing_sha256'] == PINS['round27/dip/Timing.json']
    result = {}
    h = timedelta(hours=1)
    end = datetime(2026, 12, 1, tzinfo=UTC)
    for key, year in [('full', 2025), ('restart', 2026)]:
        before = old['windows'][key]
        start = datetime(year, 8, 1, tzinfo=UTC)
        parse = datetime.fromisoformat
        assert start == parse(before['first_decision'])
        assert start-168*h == parse(before['first_label'])
        assert start-h == parse(before['newest_label'])
        reviews = (end-start)//(6*h)
        assert reviews == before['reviews'] == times['counts'][key]['complete_prior_windows']
        assert start-25*h >= start-168*h
        assert parse(before['last_entry'])+24*h == parse(before['last_scheduled_sale']) < end
        assert parse(before['last_possible_review'])+25*h == parse(before['last_scheduled_sale'])
        assert all(parse(t)+25*h >= end for t in before['too_late_even_if_nominated'])
        assert before['calendar_eligible'] == reviews - len(before['too_late_even_if_nominated'])
        result[key] = dict(reviews=reviews, calendar_only=before['calendar_eligible'],
                           first_ratio_denominator=(start-25*h).isoformat(),
                           last_possible_review=before['last_possible_review'])
    return result


def invented():
    # Hour offsets relative to the decision. The first A-G fixture has four risers.
    values = {(s,t):Decimal(100) for s in 'ABCDEFG' for t in range(-168,0)}
    for s in 'BCDE':
        values[s,-1] = Decimal(102)
    for s in 'FG':
        values[s,-1] = Decimal(98)
    return values


def inspect_fixture(values):
    read = []
    rising = 0
    moves = {}
    for s in 'ABCDEFG':
        prices = {}
        for t in range(-168,0):
            read.append((s,t))
            v = values.get((s,t))
            if not isinstance(v, Decimal) or not v.is_finite() or v <= 0:
                raise ValueError('withhold malformed input')
            prices[t] = Fraction(v)
        rising += prices[-1] > prices[-25]
        # The first change ends at -24. The last ends at -1.
        moves[s] = sum((prices[t]/prices[t-1]-1)**2 for t in range(-24,0))
    low = min(moves.values())
    winners = [s for s in moves if moves[s] == low]
    pick = winners[0] if rising >= 4 and len(winners) == 1 else None
    return pick, rising, moves, read


def timing_gate(pick, prior_sale, end, at_close, at_open):
    """Synthetic course of events at D=0. No account arithmetic."""
    if not pick:
        return 'blank'
    if prior_sale >= 0:
        return 'busy'
    if 25 >= end:
        return 'late'
    if not at_close:
        return 'close'
    return pick if at_open else 'open'


def examples():
    passed = []
    def require(name, verdict):
        assert verdict, name
        passed.append(name)
    base = invented()
    pick, n, moves, read = inspect_fixture(base)
    require('all 1176 labels and no future field', len(read) == len(set(read)) == 1176 and set(read) == set(base))
    require('exactly four risers allow a flat winner', n == 4 and pick == 'A' and moves['A'] == 0)
    require('a small falling winner is eligible', inspect_fixture({**base, ('A', -1):Decimal('99.99')})[0] == 'A')
    require('equal minima abstain', inspect_fixture({**base, ('F', -1):Decimal(100)})[0] is None)
    require('breadth includes period boundary -25',
            inspect_fixture({**base, ('B',-25):Decimal(102)})[:2] == (None,3))
    require('latest close is -1', inspect_fixture({**base, ('B',-1):Decimal(100)})[:2] == (None,3))
    failed, weak, diagnostics, _ = inspect_fixture({**base, ('B',-1):Decimal(100)})
    minimum = min(diagnostics.values())
    require('keep reduced minimum and ties when breadth fails', failed is None and weak == 3
            and (minimum.numerator, minimum.denominator) == (0,1)
            and sum(v == minimum for v in diagnostics.values()) == 2)
    require('current and next-hour shocks cannot guide choice',
            inspect_fixture({**base, ('A',0):Decimal(999), ('B',1):Decimal(1)})[:3] == (pick,n,moves))
    # Same bar labels, different hypothetical delivery times in seconds relative to D.
    delivered = {key:(key[1]+1)*3600 for key in read}
    late = {**delivered, ('G',-1):3601}
    require('a complete historical window cannot prove receipt by D+1',
            delivered.keys() == late.keys() and max(delivered.values()) == 0
            and max(late.values()) > 3600)
    require('old valid price is outside calculation',
            inspect_fixture({**base, ('A',-26):Decimal(20)})[:3] == (pick,n,moves))
    varying = {**base, ('A',-24):Decimal(150), ('F',-1):Decimal('99.99')}
    q, _, totals, _ = inspect_fixture(varying)
    require('first two changes count separately even when reversed',
            q == 'F' and totals['A'] == Fraction(1,4)+Fraction(1,9))
    for label, bad in [
        ('missing old warmup withholds even if outside formula', {k:v for k,v in base.items() if k != ('G',-168)}),
        ('absent last close cannot use D', {k:v for k,v in {**base, ('G',0):Decimal(100)}.items() if k != ('G',-1)}),
        ('invalid close on losing asset withholds', {**base, ('F',-33):Decimal('NaN')}),
        ('zero denominator withholds', {**base, ('E',-25):Decimal(0)})]:
        try:
            inspect_fixture(bad)
        except ValueError:
            passed.append(label)
        else:
            raise AssertionError(label)
    require('cash test cannot substitute a different winner', timing_gate(pick,-1,26,False,True) == 'close')
    require('opening refusal cannot revise ranking', timing_gate(pick,-1,26,True,False) == 'open')
    require('prior sale hour blocks', timing_gate(pick,0,26,True,True) == 'busy')
    require('expiry must precede end', timing_gate(pick,-1,25,True,True) == 'late')
    require('calendar allows D+25 when end is D+26', timing_gate(pick,-1,26,True,True) == pick)
    require('blank precedes account checks', timing_gate(None,0,25,False,False) == 'blank')
    return passed


if __name__ == '__main__':
    print(json.dumps(dict(prior_sha256=PINS, timing=clocks(), synthetic=examples()), indent=2))
