"""Bound local inputs for PIP-209. Python 3.12 standard library only."""
import calendar
import csv
import hashlib
import io
import json
import math
import re
import struct
import zipfile
from collections import namedtuple
from datetime import datetime, UTC
from decimal import Decimal, localcontext
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
ZIP_ROOT = LAB / 'later_archive'
SYMBOLS = tuple(s + 'USDT' for s in ('BNB', 'BTC', 'ETH', 'SOL', 'TAO', 'XRP', 'ZEC'))
MONTHS = tuple(f'2026-{k:02}' for k in range(8, 12))
Bar = namedtuple('Bar', 'open high low close quote count buy')
PINS = {
    'protocol.json': 'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0',
    'inputs/majors.json': '1ad74670e29771cdcafae4ba828b389dac7309f3ef3a6da488ef2c6c653cbe32',
    'inputs/majors.bin': '7f0daa28f075b9fd1d5baba316e68fe18fdf85448f1616b408bcf50882d8c614',
    'later_archive/Manifest.json': 'd3bf659e2ffd8cfc24c7777da16c094f2b2f361e4b2ae84b907abe9a39130ed6',
    'run01/arm-11.json': '1829065ef9e2a4b2990f5471f7bb394b23e12bea351431a5e888d316a0712ac6',
    'run01/receipt.json': 'd5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e',
    'teams/later_prices/Receipt.json': '2c47b01df465b4a07ba00f9877d59919059ba9e21db4ab5a3fb4fd3ccd147c42',
    'teams/later_prices/Calendar.json': 'c67843d28fc3fdb35d997e28778fb335ffd215b926e95f48ba49c3c4145bd1cf',
    'teams/later_prices/Results.json': 'a51ad4e0bd77e2e4d11e3499d9983f06027eb005c34bb2eed3a3de15d67e11c2',
}
# The complete manifest pins each sidecar and ZIP. No remotes are consulted.
def require(flag, reason):
    if not flag:
        raise ValueError(reason)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def read(p, bound=12_000_000, expected=None):
    require(p.is_file() and p == p.resolve() and not p.is_symlink(), f'file {p.name}')
    require(0 < p.stat().st_size <= bound, f'size {p.name}')
    blob = p.read_bytes()
    require(len(blob) <= bound and (expected is None or digest(blob) == expected), f'changed {p.name}')
    return blob


def bound_input(name):
    return read(LAB / name, expected=PINS[name])


def encoded(value, compact=False):
    options = ({'separators': (',', ':')} if compact else {'indent': 2})
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True, **options) + '\n').encode()


def save(filename, value, compact=False, verify=False):
    p = HERE / filename
    require(p.parent == HERE and p == p.resolve() and not p.is_symlink(), 'destination')
    blob = encoded(value, compact)
    if not p.exists() and not verify:
        with p.open('xb') as writer:
            writer.write(blob)
    require(read(p, 30_000_000) == blob, f'different {filename}')
    return digest(blob)


def hour(ym):
    return int(datetime.fromisoformat(ym + '-01').replace(tzinfo=UTC).timestamp()) // 3600


START = hour('2024-07')
LINK = hour('2026-08')
END = hour('2026-12')


def manifest():
    result = json.loads(bound_input('later_archive/Manifest.json'))
    require(result['hours'] == 7 * (END-LINK) and result['complete'] is True and result['error'] is None, 'manifest')
    records = result['sources']
    expected = {(s, m) for s in SYMBOLS for m in MONTHS}
    require(len(records) == len(expected) and {(r['symbol'], r['month']) for r in records} == expected, 'roster')
    for r in records:
        s, m = r['symbol'], r['month']
        n = 24 * calendar.monthrange(2026, int(m[-2:]))[1]
        require(r['file'] == f'{s}-1h-{m}.zip' and r['bars'] == n == r['hours']
                and r['inactive'] == r['missing'] == 0, 'archive metadata')
    return records


def expected_inputs():
    result = dict(PINS)
    for m in manifest():
        name = 'later_archive/' + m['file']
        result[name] = m['sha256']
        result[name + '.CHECKSUM'] = m['checksum_sha256']
    return result


def bound_files():
    result = expected_inputs()
    for name, pin in result.items():
        read(LAB / name, expected=pin)
    return result


def base_tape():
    protocol = json.loads(bound_input('protocol.json'))['data']
    desc = json.loads(bound_input('inputs/majors.json'))
    binary = bound_input('inputs/majors.bin')
    require(protocol['sources']['majors']['bin'] == digest(binary) == desc['sha'], 'base protocol')
    require(protocol['sources']['majors']['json'] == PINS['inputs/majors.json'], 'descriptor')
    require(desc['source'] == '761391255516741359daed3bdceb84a03d897089060fac157ae9127a4e9ec078', 'earlier archive')
    require(desc['symbols'] == list(SYMBOLS) and desc['bar'] == 'open high low close quote count takerQuote'
            and desc['group'] == 'majors' and desc['start'] == START * 3600 and desc['end'] == LINK * 3600
            and desc['hours'] == LINK - START, 'base shape')
    fmt = struct.Struct('<7d')
    require(len(binary) == len(SYMBOLS) * (LINK - START) * fmt.size, 'tape size')
    iterator = fmt.iter_unpack(binary)
    tape = {}
    for s in SYMBOLS:
        series = []
        for _ in range(LINK - START):
            b = Bar._make(next(iterator))
            require(all(map(math.isfinite, b)) and 0 < b.low <= min(b.open, b.close)
                    and max(b.open, b.close) <= b.high and 0 <= b.buy <= b.quote and b.quote > 0
                    and b.count > 0 and b.count.is_integer(), 'base row')
            series.append(b)
        tape[s] = series
    require(next(iterator, None) is None, 'extra data')
    return tape


DEC = re.compile(r'[0-9]{1,25}(?:\.[0-9]{1,14})?')
DUST = Decimal('0.00000001')
LO = Decimal('0.999')
HI = Decimal('1.001')


def decode_bar(fields, expected_hour):
    require(len(fields) == 12 and all(DEC.fullmatch(v) for v in fields), 'shape')
    micro = 3_600_000_000
    require(int(fields[0]) == expected_hour * micro and int(fields[6]) == (expected_hour + 1) * micro - 1, 'clock')
    o, h, l, c, v, q, bought, quote_bought = (Decimal(fields[k]) for k in (1, 2, 3, 4, 5, 7, 9, 10))
    count = int(fields[8])
    require(0 < l <= min(o, c) and max(o, c) <= h and min(v, q, count) > 0, 'activity')
    require(0 <= bought <= v and 0 <= quote_bought <= q, 'bounds')
    require(LO * l * v <= q <= HI * h * v, 'total volume')
    for base, quote in ((bought, quote_bought), (v - bought, q - quote_bought)):
        require(LO * l * max(0, base - DUST) <= quote + DUST
                and max(0, quote - DUST) <= HI * h * (base + DUST), 'split')
    return Bar(float(o), float(h), float(l), float(c), float(q), count, float(quote_bought))


def extension_zip(record):
    name = record['file']
    primary = read(ZIP_ROOT / name, 250_000, record['sha256'])
    side = read(ZIP_ROOT / (name + '.CHECKSUM'), 256, record['checksum_sha256'])
    require(side.decode('ascii').split() == [digest(primary), name], 'sidecar')
    with zipfile.ZipFile(io.BytesIO(primary)) as z:
        require(len(z.infolist()) == 1, 'single CSV')
        member = z.infolist()[0]
        require(member.filename == name.removesuffix('.zip') + '.csv' and 0 < member.file_size <= 350_000
                and member.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                and member.flag_bits & 1 == 0, 'CSV type')
        body = z.read(member).decode('ascii')
    rows = csv.reader(io.StringIO(body), strict=True)
    start = hour(record['month'])
    with localcontext() as ctx:
        ctx.prec = 90
        series = [decode_bar(fields, start + slot) for slot, fields in enumerate(rows)]
    require(len(series) == record['hours'], 'hour count')
    return series


def load():
    series = base_tape()
    for m in sorted(manifest(), key=lambda r: r['month']):
        s = m['symbol']
        require(len(series[s]) == hour(m['month']) - START, 'continuity')
        series[s].extend(extension_zip(m))
    require(all(len(rows) == END - START for rows in series.values()), 'all bars')
    return series
