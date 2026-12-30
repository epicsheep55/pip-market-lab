"""Read only the pinned public market inputs. Never extrapolate through a gap."""
import csv
import hashlib
import io
import json
import struct
import zipfile
from calendar import monthrange
from datetime import UTC, datetime
from decimal import Decimal as D
from pathlib import Path

LAB = Path(__file__).resolve().parents[4]
OLD = LAB.parent / 'pip-leap/architecture'
LATER = LAB / 'later_archive'
SYMS = tuple(s + 'USDT' for s in 'BNB BTC ETH SOL TAO XRP ZEC'.split())
BAR = struct.Struct('<7d')
H = 3600


def t(month, day=1, hour=0):
    return int(datetime(2026, month, day, hour, tzinfo=UTC).timestamp())


def need(condition, msg):
    if not condition:
        raise ValueError(msg)


def digest(path):
    need(path.resolve() == path and path.is_file(), path.name)
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def pinned(path, expected):
    need(path.stat().st_size < 1_000_000 and digest(path) == expected, path.name)
    return json.loads(path.read_bytes())


def read_bar(row, stamp, unit):
    need(len(row) == 12 and int(row[0]) == stamp * unit and
         int(row[6]) == (stamp + H) * unit - 1, ('time', stamp))
    o, high, low, c, base, quote, buyer, paid = (
        D(row[i]) for i in (1, 2, 3, 4, 5, 7, 9, 10))
    trades = int(row[8])
    need(all(x.is_finite() for x in (o, high, low, c, base, quote, buyer, paid))
         and 0 < low <= min(o, c) <= max(o, c) <= high
         and min(base, quote, trades) > 0
         and 0 <= buyer <= base and 0 <= paid <= quote, ('invalid', stamp))
    need(low * D('.999') * base <= quote <= high * D('1.001') * base, ('value', stamp))
    dust = D('1e-8')
    for v, q in ((buyer, paid), (base - buyer, quote - paid)):
        need(low * D('.999') * (v - dust) <= q + dust and
             q - dust <= high * D('1.001') * (v + dust), ('split', stamp))
    return tuple(map(float, (o, high, low, c, quote, trades, paid)))


def archive(folder, sym, month, entry):
    stem = f'{sym}-1h-2026-{month:02}'
    z = folder / (stem + '.zip')
    side = folder / (z.name + '.CHECKSUM')
    hours = 24 * monthrange(2026, month)[1]
    need(z.stat().st_size <= 250_000 and side.stat().st_size <= 256 and
         side.resolve() == side and entry['file'] == z.name and
         entry['bars'] == entry['hours'] == hours and not entry['inactive']
         and digest(z) == entry['sha256']
         and side.read_text('ascii').split() == [entry['sha256'], z.name], stem)
    if month != 7:
        need(digest(side) == entry['checksum_sha256'] and entry['missing'] == 0, stem)
    with zipfile.ZipFile(z) as source:
        member, = source.infolist()
        need(member.filename == stem + '.csv' and member.file_size <= 350_000
             and not member.flag_bits & 1 and member.compress_type in (0, 8), stem)
        with source.open(member) as raw:
            rows = csv.reader(io.TextIOWrapper(raw, encoding='ascii', newline=''), strict=True)
            for i, row in zip(range(hours), rows, strict=True):
                stamp = t(month) + H * i
                yield stamp, read_bar(row, stamp, 1_000_000)


def field():
    seals = pinned(LAB / 'teams/forward_recount/Prefix.json',
                   '5c18b4107b2c808de7b9f86741b170ba357c3b90d49368d73aeb135ec1012069')
    seen = {s: {} for s in SYMS}
    for name, end in [('a.json', t(12, 27, 21)), ('b.json', t(12, 28, 3))]:
        sample = pinned(LAB / 'field' / name, seals[name])
        need(sample['asof'] == end and not sample['halt'] and
             tuple(sample['priced'][:7]) == SYMS, name)
        for i, sym in enumerate(SYMS):
            rows = sample['bars'][sym]
            rec = sample['attempts'][i]
            blob = json.dumps(rows, separators=(',', ':')).encode('ascii')
            need(rec['status'] == 200 and rec['method'] == 'klines' and
                 hashlib.sha256(blob).hexdigest() == rec['digest'], (name, sym))
            for stamp, row in zip(range(end - 168 * H, end, H), rows, strict=True):
                read_bar(row, stamp, 1_000)
                need(seen[sym].setdefault(stamp, row) == row, ('overlap', sym, stamp))
    for sym in SYMS:
        need(list(seen[sym]) == list(range(t(12, 20, 21), t(12, 28, 3), H)), sym)
    return seen


def bars():
    """Yield (symbol, UTC opening second, OHLC/quote/count/takerQuote), preserving gaps."""
    plan = pinned(LAB / 'protocol.json',
                  'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0')
    pins = plan['data']['sources']['majors']
    info = pinned(LAB / 'inputs/majors.json', pins['json'])
    path = LAB / 'inputs/majors.bin'
    need(digest(path) == pins['bin'] == info['sha'] and tuple(info['symbols']) == SYMS
         and info['start'] + info['hours'] * H == info['end'] == t(8)
         and path.stat().st_size == len(SYMS) * info['hours'] * BAR.size, 'majors')
    old = pinned(OLD / 'manifest.json', info['source'])['sources']
    later = pinned(LATER / 'Manifest.json',
                   'd3bf659e2ffd8cfc24c7777da16c094f2b2f361e4b2ae84b907abe9a39130ed6')
    need(later['complete'] and len(later['sources']) == 28, 'release')
    pairs = [x for x in old if x['month'] == '2026-07'] + later['sources']
    index = {(x['symbol'], x['month']): x for x in pairs}
    need(len(pairs) == len(index) == 35, 'pairs')
    december = field()
    with path.open('rb') as tape:
        for j, sym in enumerate(SYMS):
            tape.seek(((j + 1) * info['hours'] - 744) * BAR.size)
            folder = (LAB.parent / 'pip-eight-evidence/macro-archive'
                      if sym == 'BTCUSDT' else OLD / 'archive')
            next_hour = t(7)
            for month in range(7, 12):
                src = folder if month == 7 else LATER
                for stamp, bar in archive(src, sym, month, index[sym, f'2026-{month:02}']):
                    need(stamp == next_hour, ('seam', sym, stamp))
                    next_hour += H
                    if month == 7:
                        need(tape.read(BAR.size) == BAR.pack(*bar), ('July', sym, stamp))
                    if stamp >= t(7, 25):
                        yield sym, stamp, bar
            need(next_hour == t(12), sym)
            for stamp, row in december[sym].items():
                if stamp < t(12, 28):
                    yield sym, stamp, read_bar(row, stamp, 1_000)


if __name__ == '__main__':
    totals = {s: [0, 0, 0] for s in SYMS}
    for symbol, ts, _ in bars():
        totals[symbol][(ts >= t(8)) + (ts >= t(12))] += 1
    expected = (t(12, 28) - t(7, 25)) // H
    print('pair,July_warmup,Aug_to_Nov,Dec_in_scope,missing')
    for symbol, counts in totals.items():
        need(counts == [168, 2928, 171], symbol)
        print(symbol, *counts, expected - sum(counts), sep=',')
    print('Verified 35 ZIPs and sidecars, 5208 July records, 14 December payloads.')
    print('December duplicates:', 7 * (2 * 168 - 174), 'Out of scope:', 7 * 3)
    print('Total available:', sum(map(sum, totals.values())), 'Required:', expected * len(SYMS))
