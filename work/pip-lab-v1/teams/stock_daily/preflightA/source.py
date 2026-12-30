"""PIP-233. Bounded, offline adjusted-closure archive parser."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal as D, localcontext
from hashlib import sha256
from pathlib import Path
import re
from calendar_check.sessions import require_complete

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
ALLOWED = (LAB / 'multi_asset', HERE / 'fixtures')
SECTORS = ('XLB', 'XLE', 'XLF', 'XLI', 'XLK', 'XLP', 'XLU', 'XLV', 'XLY')
DIGEST = re.compile(r'[0-9a-f]{64}\Z')
NAME = re.compile(r'[A-Z][A-Z0-9]*(?:[.-][A-Z0-9]+)*\Z')
NUMBER = re.compile(r'[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,2})?\Z')
DAY = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}\Z')
MAX_BYTES = 96 * 1024 * 1024
MAX_COLUMNS = 600
PRECISION = 124

@dataclass(frozen=True)
class Archive:
    digest: str
    dates: tuple  # Dated prefix. No future price is retained.
    prices: dict
    prefix_digest: str

    @property
    def as_of(self):
        return self.dates[-1].isoformat()

def check(cond, explanation):
    if not cond:
        raise ValueError(explanation)

def session_date(label):
    check(type(label) is str and DAY.fullmatch(label), 'Expected an ISO date in YYYY-MM-DD format')
    try:
        return date.fromisoformat(label)
    except ValueError as e:
        raise ValueError('Invalid calendar date') from e

def input_path(label):
    check(type(label) is str and label and len(label) <= 490, 'Invalid archive path')
    raw = label.replace('\\', '/')
    check(not raw.startswith('//') and not re.search(r'[:*?"<>|\x00-\x1f]', raw[2:] if re.match('^[A-Za-z]:/', raw) else raw),
          'Use a local CSV file')
    path = Path(raw)
    check('..' not in path.parts and path.suffix == '.csv', 'Use a CSV below the approved local folder')
    if raw.startswith('multi_asset/'):
        path = LAB / path
    elif raw.startswith('fixtures/'):
        path = HERE / path
    elif not path.is_absolute():
        path = Path.cwd() / path
    allowed = next((p for p in ALLOWED if path.is_relative_to(p)), None)
    check(allowed is not None, 'Source must be below lab multi_asset or stock_daily/fixtures')
    for part in (allowed, *reversed(path.parents[:len(path.parts)-len(allowed.parts)-1]), path):
        check(not part.is_symlink() and not part.is_junction(), 'Archive must be a regular local file')
    check(path.resolve() == path and path.is_file(), 'Missing or indirect archive')
    check(0 < path.stat().st_size <= MAX_BYTES, 'Invalid archive size')
    return path

def load(file, digest, as_of):
    check(type(digest) is str and DIGEST.fullmatch(digest), 'Supply the exact lowercase SHA-256')
    cutoff = session_date(as_of)
    path = input_path(file)
    with path.open('rb') as f:
        data = f.read(MAX_BYTES + 1)
    return parse(data, digest, cutoff)

def parse(raw, digest, cutoff):
    check(type(cutoff) is date, 'Supply the requested session')
    check(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES, 'Invalid source')
    check(type(digest) is str and DIGEST.fullmatch(digest) and sha256(raw).hexdigest() == digest,
          'Source fingerprint mismatch')
    check(raw.isascii(), 'Expected an ASCII CSV')
    clean = raw.replace(b'\r\n', b'\n').removesuffix(b'\n')
    check(b'\r' not in clean and clean.count(b'\n') <= 8053, 'Invalid line endings or excess sessions')
    lines = clean.decode('ascii').split('\n')
    fields = lines[0].split(',')
    tickers = fields[1:]
    check(fields[0] == 'Date' and 0 < len(tickers) <= MAX_COLUMNS and 'SPY' in tickers,
          'Expected Date and a nonempty symbol list including SPY')
    check(tickers == sorted(set(tickers)) and
          all(0 < len(k) <= 18 and NAME.fullmatch(k) for k in tickers),
          'Symbols must be unique, alphabetical and canonical')
    dates, prices = [], {k: [] for k in tickers}
    prefix = sha256((lines[0] + '\n').encode('ascii'))
    for line_no, line in enumerate(lines[1:], 2):
        parts = line.split(',')
        check(len(parts) == len(fields), f'Unexpected width at row {line_no}')
        day = session_date(parts[0])
        dates.append(day)
        for ticker, text in zip(tickers, parts[1:], strict=True):
            check(0 < len(text) <= 52 and NUMBER.fullmatch(text), f'Invalid price at row {line_no}, symbol {ticker}')
            x = D(text)
            check(D('1e-12') <= x <= D('1e12') and x.is_finite(), f'Out-of-range price at row {line_no}, symbol {ticker}')
            if day <= cutoff:
                prices[ticker].append(x)
        if day <= cutoff:
            prefix.update((line + '\n').encode('ascii'))
    require_complete(dates)
    check(cutoff in dates, 'Requested close missing. Select an archived session, with no date substitution')
    dates = tuple(dates[:dates.index(cutoff) + 1])
    check(len(prices['SPY']) == len(dates), 'Invalid dated prefix')
    return Archive(digest, dates, {k: tuple(v) for k,v in prices.items()}, prefix.hexdigest())

def fmt(x):
    if x is None:
        return None
    with localcontext() as ctx:
        ctx.prec = PRECISION
        y = x.quantize(D('0.000000000001'))
        return format(abs(y) if y == 0 else y, 'f')

def change(a, b):
    return D(100) * (a - b) / b

def metadata(archive):
    return {
        'as_of': archive.as_of,
        'first_session': archive.dates[0].isoformat(),
        'session_count': len(archive.dates),
        'source_sha256': archive.digest,
        'through_as_of_lf_sha256': archive.prefix_digest,
        'scope': 'Historical adjusted closing prices. Local market session dates. Research only.',
        'price_assumption': 'The supplier must verify dividends, splits and chronology. These prices cannot establish live fills.',
        'reference': 'SPY',
    }
