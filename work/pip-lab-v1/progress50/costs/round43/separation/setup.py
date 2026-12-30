"""Conditional new-account deposits in lamports. No setup or repayment is observed."""
from hashlib import sha256
import json
from pathlib import Path


RENT_HASH = '7e3286dc3befc3d50ba23d53208fc5f84af7fc596f76626dd186a1819c0bce6f'


def _scenarios(records):
    if type(records) is not list or len(records) != 2:
        raise ValueError('Expected one record per supported size')
    amounts = {}
    for row in records:
        if type(row) is not dict:
            raise ValueError('Expected a rent record')
        size, amount = row.get('size'), row.get('lamports')
        if type(size) is not int or size not in (165, 170) or size in amounts:
            raise ValueError('Missing, repeated or unsupported size')
        if type(amount) is not int or amount <= 0:
            raise ValueError('Expected positive whole lamports')
        amounts[size] = amount
    classic, newer = amounts[165], amounts[170]
    if classic > newer or classic + newer > 5_000_000:
        raise ValueError('Inconsistent rent amounts or reserve above archived cap')
    # Count distinct accounts even when the byte sizes match. The bridge
    # always uses the original program. These six scenarios are alternatives.
    return {'none': 0, '165': classic, '170': newer,
            '165+bridge': classic + classic, '170+bridge': newer + classic,
            'bridge': classic}


def load(steps: Path) -> dict:
    source = steps / 'size' / 'Rents.json'
    raw = source.read_bytes()
    if sha256(raw).hexdigest() != RENT_HASH:
        raise ValueError('Archived minimum-deposit evidence has changed')
    return _scenarios(json.loads(raw)['records'])


def tests() -> int:
    first = dict(size=165, lamports=113)
    other = dict(size=170, lamports=127)
    expected = {'none': 0, '165': 113, '170': 127, '165+bridge': 226,
                '170+bridge': 240, 'bridge': 113}
    assert _scenarios([first, other]) == expected
    assert _scenarios([other, first]) == expected
    same = _scenarios([first, dict(other, lamports=113)])
    assert same['165+bridge'] == same['170+bridge'] == 226
    edge = [dict(first, lamports=2_499_999), dict(other, lamports=2_500_001)]
    assert _scenarios(edge)['170+bridge'] == 5_000_000
    count = 4
    for bad in (
        [first], [first, first], [first, other, other], [first, dict(other, size=171)],
        [first, dict(other, size=170.0)], [first, {}], [first, None],
        [first, dict(other, lamports=0)], [dict(first, lamports=True), other],
        [first, dict(other, lamports=127.0)], [first, dict(other, lamports=112)],
        [edge[0], dict(other, lamports=2_500_002)],
    ):
        try:
            _scenarios(bad)
        except ValueError:
            count += 1
        else:
            raise AssertionError('Accepted invalid deposit evidence')
    return count
