"""Offline, independent price reader for PIP-172. Keys are integral UTC epoch hours."""
import hashlib
import json
import math
import struct
import sys
from collections import namedtuple
from pathlib import Path

HERE = Path(__file__).resolve().parent
PUBLIC = HERE.parents[2] / 'inputs'
HEADERS = {
    'majors': '1ad74670e29771cdcafae4ba828b389dac7309f3ef3a6da488ef2c6c653cbe32',
    'solana': 'e5ee0a9524cb263600c9584324fe5a3b4f84133a5fd9482ec6382f24e40638ef',
}
Hour = namedtuple('Hour', ['open', 'low', 'close'])


def sha(data):
    return hashlib.sha256(data).hexdigest()


def panel(basket):
    assert sys.version_info[:2] == (3, 12)
    metadata = (PUBLIC / (basket + '.json')).read_bytes()
    assert sha(metadata) == HEADERS[basket]
    info = json.loads(metadata)
    assert info['group'] == basket
    assert info['bar'] == 'open high low close quote count takerQuote'
    assert info['start'] % 3600 == 0 and info['end'] - info['start'] == 3600 * info['hours']
    raw = (PUBLIC / (basket + '.bin')).read_bytes()
    assert sha(raw) == info['sha']
    assert len(raw) == 7 * info['hours'] * 56
    first = info['start'] // 3600
    symbols = info['symbols']
    assert len(set(symbols)) == len(symbols) == 7
    quotes = {s: {} for s in symbols}
    for k, row in enumerate(struct.iter_unpack('<ddddddd', raw)):
        s, i = divmod(k, info['hours'])
        if not any(row):
            continue
        o, h, l, c, q, n, b = row
        assert all(math.isfinite(x) for x in row)
        assert 0 < l <= min(o,c) <= max(o,c) <= h
        assert q > 0 and n > 0 and n.is_integer() and 0 <= b <= q
        quotes[symbols[s]][first+i] = Hour(o,l,c)
    return quotes, info


if __name__ == '__main__':
    for basket in HEADERS:
        observations, meta = panel(basket)
        print(basket, 'missing hours', {key: meta['hours']-len(val) for key,val in observations.items()})
