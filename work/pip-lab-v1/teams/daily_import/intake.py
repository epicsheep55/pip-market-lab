"""PIP-248. Local daily research on one typed, explicitly dated file bundle."""
import argparse
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
STOCK = HERE.parent / 'stock_daily'
ARCHIVE = HERE.parents[1] / 'multi_asset' / 'Adjusted.csv'
ARCHIVE_PIN = '09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58'
SAVED_PIN = '05c0f05eac675f8056aa215c7ea1c48639b973977aab8d0e0a4582269cb65b3e'
EXAMPLE_OPENING = '1e76f1a31e2c5b836e3f28969b6c79a022d5f21c4a8fdc080ac9d8d06a3c1650'
PINS = {
    'scanner.py': '387d44823a0399328fcd42c6953c6536771f3e2ff86748f7edcc86d2550a4f1e',
    'source.py': '53e9bd9b6433e296e7fb3849cff7a63178dcd4771a39ad928da73b21fc5f3919',
    'calendar_check/sessions.py': 'ff6af6f012cc7fdf8936712ad81427342c2a5158fd7fbdf3fd7d0e03babc2fd8',
}
TICKERS = 'COST EEM EFA GLD GOOGL IEF IWM JNJ JPM KO NVDA QQQ SPY WMT XLB XLE XLF XLI XLK XLP XLU XLV XLY XOM'.split()
HEADER = 'Date,' + ','.join(TICKERS)
SLUG = re.compile(r'[a-z][a-z0-9_-]{0,31}')
HASH = re.compile(r'[0-9a-f]{64}')
NUM = re.compile(r'(?:0|[1-9][0-9]{0,9})(?:\.[0-9]{1,22})?')
BASIS = 'USD-split-and-distribution-adjusted-close'
FIRST = date(2014, 12, 31)
DAY = timedelta(days=1)


class Withheld(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise Withheld(message)


def digest(data):
    return sha256(data).hexdigest()


def compact(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('ascii')


def parse_json(data):
    def unique(pairs):
        result = dict(pairs)
        require(len(pairs) == len(result), 'Duplicate JSON field')
        return result
    value = json.loads(data.decode('ascii'), object_pairs_hook=unique)
    require(type(value) is dict, 'Expected a JSON object')
    return value


def day(text):
    require(type(text) is str and re.fullmatch('[0-9]{4}-[0-9]{2}-[0-9]{2}', text), 'Invalid ISO session')
    d = date.fromisoformat(text)
    require(d >= FIRST, 'Session precedes the study window')
    return d


def regular(path):
    require(not path.is_symlink() and not path.is_junction() and path.resolve() == path,
            'Indirect paths are unavailable')


def read(path, limit=8_000_000):
    regular(path)
    require(path.is_file() and path.stat().st_nlink == 1, 'Expected one regular local file')
    with path.open('rb') as f:
        b = f.read(limit + 1)
    require(0 < len(b) <= limit, 'File size outside allowed range')
    return b


def directory(root, *parts, create=False):
    current = root
    for part in parts:
        current /= part
        regular(current)
        if create:
            current.mkdir(exist_ok=True)
        require(current.is_dir(), 'Missing local directory')
    return current


def dependencies():
    for name, pin in PINS.items():
        require(digest(read(STOCK / name)) == pin, 'PIP-233 dependency changed')
    sys.path.insert(0, str(STOCK))
    try:
        import source, scanner
        from calendar_check import sessions
    finally:
        sys.path.pop(0)
    for module, name in ((source, 'source.py'), (scanner, 'scanner.py'), (sessions, 'calendar_check/sessions.py')):
        require(Path(module.__file__).resolve() == STOCK / name, 'Unexpected calculation module')
    return source, scanner, sessions


def rows(raw, header):
    clean = raw.replace(b'\r\n', b'\n').removesuffix(b'\n')
    require(clean.isascii() and b'\r' not in clean and 1 <= clean.count(b'\n') <= 20_000,
            'Malformed CSV or unsupported size')
    lines = clean.decode('ascii').split('\n')
    require(lines[0] == header, 'Missing, duplicated or incorrect columns')
    return lines


def prefix(lines, n):
    return digest(('\n'.join(lines[:n + 1]) + '\n').encode('ascii'))


def certification(bundle, pin, kind, now):
    require({p.name for p in bundle.iterdir()} == {'Prices.csv', 'Sessions.csv', 'Certification.json'},
            'Exactly three input files required')
    raw = read(bundle / 'Certification.json', 4096)
    require(HASH.fullmatch(pin) and digest(raw) == pin, 'Independent certificate fingerprint mismatch')
    c = parse_json(raw)
    constants = dict(schema='pip248-v1', kind=kind,
                     permission='invented-only' if kind == 'invented' else 'private-research',
                     basis=BASIS, venue='US-equity-session', reviewed_actions=True, new_splits=False,
                     revisions=False, independent_calendar=True)
    require(set(c) == set(constants) | set('first last published_utc source_id calendar_id prices_sha256 '
                                          'sessions_sha256 previous_certificate_sha256'.split()),
            'Wrong certificate fields')
    require(all(type(c[k]) is type(v) and c[k] == v for k, v in constants.items()),
            'Source, permission, calendar, adjustment or corporate action check failed')
    ids = c['source_id'], c['calendar_id']
    require(all(type(x) is str and SLUG.fullmatch(x) for x in ids) and ids[0] != ids[1],
            'Require distinct public source and calendar identifiers')
    if kind == 'invented':
        require(ids == ('invented-prices', 'invented-calendar'), 'Invalid fixture identifiers')
    else:
        require(not any(x.startswith(('invented', 'fixture', 'demo', 'archive', 'pip239')) for x in ids),
                'Reserved identifier for a different source')
    for name in ['prices_sha256', 'sessions_sha256', 'previous_certificate_sha256']:
        if name == 'previous_certificate_sha256' and c[name] is None:
            continue
        require(type(c[name]) is str and HASH.fullmatch(c[name]), 'Invalid source fingerprint')
    first, last = day(c['first']), day(c['last'])
    stamp = datetime.strptime(c['published_utc'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    require(first < last and c['published_utc'] == stamp.strftime('%Y-%m-%dT%H:%M:%SZ')
            and datetime(last.year, last.month, last.day, 22, tzinfo=timezone.utc) <= stamp <= now,
            'Future, incomplete or inconsistent publication time')
    p, s = read(bundle / 'Prices.csv'), read(bundle / 'Sessions.csv', 512_000)
    require(digest(p) == c['prices_sha256'] and digest(s) == c['sessions_sha256'],
            'CSV fingerprint mismatch')
    return c, rows(p, HEADER), rows(s, 'Date,Status')


def sessions(c, lines, calendar):
    start, end = day(c['first']), day(c['last'])
    require(len(lines) == (end - start).days + 2, 'Calendar must include every day')
    expected = set(calendar.sessions(start, min(end, calendar.LAST))) if start <= calendar.LAST else set()
    opens = []
    for i, line in enumerate(lines[1:]):
        d = start + i * DAY
        require(line in (f'{d},OPEN', f'{d},CLOSED'), 'Missing, duplicated or invalid calendar day')
        is_open = line.endswith(',OPEN')
        require(d > calendar.LAST or (d in expected) == is_open, 'Calendar conflicts with PIP-233')
        if is_open:
            require(d.weekday() < 5 and (not opens or (d - opens[-1]).days <= 5), 'Suspicious market gap')
            opens.append(d)
    require(len(opens) >= 253 and opens[0] == start and opens[-1] == end,
            'Require 253 sessions and matching endpoints')
    return opens


def inspect_prices(lines, opened, cutoff, c, source):
    require(len(lines) == len(opened) + 1, 'Wrong number of complete price rows')
    require(cutoff in opened, 'Requested session unavailable')
    values = {k: [] for k in TICKERS}
    prior = None
    with localcontext() as ctx:
        ctx.prec = 100
        for i, d in enumerate(opened, 1):
            fields = lines[i].split(',')
            require(fields[0] == str(d) and len(fields) == len(TICKERS) + 1,
                    f'Session or width mismatch at row {i+1}')
            current = []
            for j, (ticker, text) in enumerate(zip(TICKERS, fields[1:], strict=True)):
                require(NUM.fullmatch(text), f'Invalid price at row {i+1}, {ticker}')
                price = Decimal(text)
                require(Decimal('0.000001') <= price <= Decimal('1000000000'),
                        f'Price outside bounds at row {i+1}, {ticker}')
                require(prior is None or 4 * abs(price - prior[j]) < prior[j],
                        f'Unreviewed move at row {i+1}, {ticker}')
                current.append(price)
                if d <= cutoff:
                    values[ticker].append(price)
            require(prior != current, f'Entire market unchanged at row {i+1}')
            if i == 1 and c['kind'] == 'provided':
                # Detect the shipped series even if relabeled or reformatted. No claim of general authenticity.
                normalized = ','.join(str(v.normalize()) for v in current).encode('ascii')
                require(digest(normalized) != EXAMPLE_OPENING, 'The supplied file contains the invented example')
            prior = current
    n = opened.index(cutoff) + 1
    return source.Archive(c['prices_sha256'], tuple(opened[:n]),
                          {k: tuple(v) for k, v in values.items()}, prefix(lines, n))


def receipt(directory_path):
    regular(directory_path)
    require(directory_path.is_dir() and {p.name for p in directory_path.iterdir()} ==
            {'Daily.md', 'Summary.json', 'Receipt.json'}, 'Incomplete earlier version')
    data = parse_json(read(directory_path / 'Receipt.json', 8192))
    seal = data.pop('seal')
    require(seal == digest(compact(data)) and data['as_of'] == directory_path.name,
            'Prior receipt changed')
    for name in ('Daily.md', 'Summary.json'):
        require(digest(read(directory_path / name, 128_000)) == data['files'][name],
                'Earlier report changed')
    data['seal'] = seal
    return data


def history(parent):
    records = []
    for path in sorted(parent.iterdir()):
        day(path.name)
        r = receipt(path)
        previous = records[-1] if records else {}
        require(r['line'] == parent.name and r['previous_seal'] == previous.get('seal')
                and r['previous_certificate_sha256'] == previous.get('certificate_sha256'),
                'Prior history missing or inconsistent')
        records.append(r)
    return records


def verify_line(records, c, pin, prices, dates, opened, replay):
    identity = digest(compact([c[k] for k in ['kind', 'source_id', 'calendar_id', 'basis', 'venue']]))
    require(not records or records[0]['identity_sha256'] == identity, 'Different source or calendar')
    if replay:
        require(any(r['certificate_sha256'] == pin and r['as_of'] == c['last'] for r in records),
                'Replay requires an accepted version')
    else:
        prev = records[-1] if records else {}
        require(c['previous_certificate_sha256'] == prev.get('certificate_sha256'),
                'Wrong prior certificate')
        require(not prev or (prev['as_of'] < c['last'] and prev['published_utc'] < c['published_utc']),
                'Backfill, stale release or duplicate')
    for r in records:
        if r['as_of'] > c['last'] and replay:
            break
        require(r['identity_sha256'] == identity and r['first_session'] == c['first']
                and r['session_count'] <= len(opened) and str(opened[r['session_count']-1]) == r['as_of']
                and r['prices_lf_sha256'] == prefix(prices, r['session_count'])
                and r['calendar_lf_sha256'] == prefix(dates, (day(r['as_of']) - opened[0]).days + 1),
                'Prior history revised or incomplete')
    return identity


def publish(parent, summary, markdown, meta, repeatable):
    target = parent / summary['as_of']
    files = {'Daily.md': markdown.encode('utf-8'), 'Summary.json': compact(summary) + b'\n'}
    data = dict(meta, as_of=summary['as_of'], first_session=summary['first_session'],
                session_count=summary['session_count'], prices_lf_sha256=summary['through_as_of_lf_sha256'],
                files={k: digest(v) for k, v in files.items()})
    data['seal'] = digest(compact(data))
    files['Receipt.json'] = compact(data) + b'\n'
    regular(target)
    if target.exists():
        require(repeatable and receipt(target) == data, 'Existing version differs or is already accepted')
    else:
        with TemporaryDirectory(dir=parent, prefix='.pending-') as tmp:
            for name, blob in files.items():
                with (Path(tmp) / name).open('xb') as f:
                    f.write(blob)
            Path(tmp).rename(target)
    require(receipt(target) == data, 'New receipt verification failed')
    return target, data['seal']


def process(o, root, now):
    source, scanner, calendar = dependencies()
    cutoff = day(o.as_of)
    require(cutoff <= now.date(), 'Future date withheld')
    command = o.command
    replay = command == 'replay'
    if command == 'archive':
        require(cutoff <= date(2026, 7, 17), 'Archive ends on 2026-07-17')
        a = source.parse(read(ARCHIVE), ARCHIVE_PIN, cutoff)
        kind, thru, stamp, pin = 'archive', '2026-07-17', None, None
        meta = {'line': 'archive', 'source_sha256': ARCHIVE_PIN}
        parent = directory(root, 'reports', 'archive', create=True)
    else:
        mode = ('demo' if o.invented else 'import') if replay else command
        kind = 'invented' if mode == 'demo' else 'provided'
        pin = o.certificate_sha256
        require(SLUG.fullmatch(o.bundle), 'Use a local bundle slug')
        bundle = directory(root, 'fixtures' if mode == 'demo' else 'inbox', o.bundle)
        c, price_lines, session_lines = certification(bundle, pin, kind, now)
        thru, stamp = c['last'], c['published_utc']
        require(replay or thru == str(cutoff), 'An update requires its exact final session')
        opened = sessions(c, session_lines, calendar)
        a = inspect_prices(price_lines, opened, cutoff, c, source)
        parent = directory(root, 'reports', mode, create=True)
        records = history(parent)
        identity = verify_line(records, c, pin, price_lines, session_lines, opened, replay)
        meta = dict(line=mode, certificate_sha256=pin, identity_sha256=identity, published_utc=stamp,
                    previous_certificate_sha256=c['previous_certificate_sha256'],
                    previous_seal=records[-1]['seal'] if records and not replay else None,
                    calendar_lf_sha256=prefix(session_lines, len(session_lines) - 1))
        if replay:
            parent = directory(root, 'reports', 'replay', mode, pin, create=True)
    scan = scanner.scan(a)
    if command == 'archive' and cutoff == date(2026, 7, 17):
        saved = read(STOCK / 'primary' / 'Scan.json')
        require(digest(saved) == SAVED_PIN and parse_json(saved) == scan, 'PIP-233 reproduction failed')
    summary = {k: scan[k] for k in ['as_of', 'first_session', 'session_count', 'source_sha256',
               'through_as_of_lf_sha256', 'breadth', 'coverage', 'market', 'reference']}
    summary.update(kind=kind, operation=command, source_through=thru, published_utc=stamp,
                   certificate_sha256=pin, scope='Private offline research', actions=0,
                   metrics_sha256=digest(compact(scan['instruments'])),
                   instruments=[{k: v for k, v in row.items() if k not in ('close', 'sma_200')}
                                for row in scan['instruments']])
    sys.path.insert(0, str(HERE))
    try:
        from daily_markdown import render
    finally:
        sys.path.pop(0)
    path, seal = publish(parent, summary, render(summary), meta, command in ('archive', 'replay'))
    return dict(status='recorded', kind=kind, as_of=str(cutoff), session_count=len(a.dates),
                folder=path.relative_to(root).as_posix(), seal=seal, actions=0)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Withheld('Invalid command. Consult --help for required arguments')


def run(args=None, root=HERE):
    p = Parser(allow_abbrev=False, description=__doc__)
    commands = p.add_subparsers(required=True, dest='command')
    for name in ('archive', 'import', 'demo', 'replay'):
        sub = commands.add_parser(name, allow_abbrev=False)
        sub.add_argument('--as-of', required=True, help='Exact session YYYY-MM-DD')
        if name != 'archive':
            sub.add_argument('--bundle', required=True, help='Local folder slug')
            sub.add_argument('--certificate-sha256', required=True, help='Independently approved fingerprint')
        if name == 'replay':
            sub.add_argument('--invented', action='store_true', help='Use only an accepted invented bundle')
    try:
        arguments = list(sys.argv[1:] if args is None else args)
        flags = [x.split('=', 1)[0] for x in arguments if x.startswith('--')]
        require(len(flags) == len(set(flags)), 'Duplicate option')
        o = p.parse_args(arguments)
        root = Path(root).absolute()
        regular(root)
        reports = directory(root, 'reports', create=True)
        lock = reports / '.writing'
        require(not lock.exists(), 'Another write or interrupted review requires attention')
        lock.mkdir()
        try:
            out = process(o, root, datetime.now(timezone.utc))
        finally:
            lock.rmdir()
        print(compact(out).decode('ascii'))
        return 0
    except (ValueError, OSError, ArithmeticError, TypeError, KeyError, RuntimeError, ImportError, IndexError) as e:
        reason = str(e) if isinstance(e, Withheld) else 'Input, verified calculation or local storage unavailable'
        print(compact(dict(status='withheld', reason=reason, actions=0)).decode('ascii'))
        return 2


if __name__ == '__main__':
    raise SystemExit(run())
