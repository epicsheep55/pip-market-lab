"""Recreate the four private reports and exercise dated rejections in an isolated directory."""
import argparse
from contextlib import redirect_stdout
from datetime import date
from decimal import Decimal
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import intake
import invented

SEED = '2026-07-17'
LATER = '2026-07-20'


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def saved(root):
    return {p.relative_to(root).as_posix(): digest(p.read_bytes())
            for p in sorted((root / 'reports').rglob('*')) if p.is_file()}


def case_bundle(root, blobs, *, prices=None, dates=None, metadata=None, provided=False):
    folder = root / ('inbox' if provided else 'fixtures') / 'challenge'
    folder.mkdir(exist_ok=True, parents=True)
    p = blobs['Prices.csv'] if prices is None else prices
    s = blobs['Sessions.csv'] if dates is None else dates
    c = json.loads(blobs['Certification.json'])
    c.update(prices_sha256=digest(p), sessions_sha256=digest(s))
    if metadata:
        c.update(metadata)
    cert = intake.compact(c)
    for name, data in [('Prices.csv', p), ('Sessions.csv', s), ('Certification.json', cert)]:
        (folder / name).write_bytes(data)
    return digest(cert)


def change_last(p, symbol, multiplier):
    rows = p.decode('ascii').splitlines()
    col = rows[0].split(',').index(symbol)
    before = Decimal(rows[-2].split(',')[col])
    final = rows[-1].split(',')
    final[col] = '' if multiplier is None else format(before * Decimal(multiplier), 'f')
    rows[-1] = ','.join(final)
    return ('\n'.join(rows) + '\n').encode('ascii')


def execute(root, checks, label, accept, mode, cutoff, bundle=None, pin=None, reason=None):
    check(label not in checks, 'Duplicate test')
    args = [mode, '--as-of', cutoff]
    if bundle:
        args += ['--bundle', bundle, '--certificate-sha256', pin]
    if mode == 'replay':
        args += ['--invented']
    before = saved(root)
    out = StringIO()
    with redirect_stdout(out):
        status = intake.run(args, root=root)
    data = json.loads(out.getvalue())
    after = saved(root)
    check(status == (0 if accept else 2) and data['actions'] == 0
          and data['status'] == ('recorded' if accept else 'withheld'), f'Unexpected outcome for {label}')
    check(all(after.get(f) == h for f, h in before.items()), f'Earlier file changed for {label}')
    if reason:
        check(reason in data.get('reason', ''), f'Unexpected refusal for {label}')
    if not accept:
        check(before == after, f'Withheld case wrote output for {label}')
    checks[label] = data['status']
    return data


def run_tests(tmp):
    checks = {}
    pins = invented.fixtures(tmp)
    for name in ('seed', 'later'):
        for f in (tmp / 'fixtures' / name).iterdir():
            check((HERE / 'fixtures' / name / f.name).read_bytes() == f.read_bytes(), 'Fixture changed')
    later = invented.build(date.fromisoformat(LATER), pins['seed'])
    p = later['Prices.csv']
    execute(tmp, checks, 'archive reproduction', True, 'archive', SEED)
    execute(tmp, checks, 'unchanged archive rerun', True, 'archive', SEED)
    execute(tmp, checks, 'archive has no later observation', False, 'archive', LATER, reason='Archive ends')
    execute(tmp, checks, 'future request', False, 'archive', '9999-12-31', reason='Future date')
    execute(tmp, checks, 'invented initial', True, 'demo', SEED, 'seed', pins['seed'])
    execute(tmp, checks, 'no unapproved replay', False, 'replay', SEED, 'later', pins['later'],
            'requires an accepted version')

    for symbol in intake.TICKERS:
        for multiplier, label in [(None, 'missing'), ('0.75', 'down 25%'), ('1.25', 'up 25%')]:
            pin = case_bundle(tmp, later, prices=change_last(p, symbol, multiplier))
            execute(tmp, checks, f'{symbol} {label}', False, 'demo', LATER, 'challenge', pin,
                    'Invalid price' if multiplier is None else 'Unreviewed move')

    for title, field, value in [
            ('changed basis', 'basis', 'USD-close'), ('split declaration', 'new_splits', True),
            ('revision declaration', 'revisions', True), ('calendar self-attested', 'independent_calendar', False),
            ('no rights', 'permission', 'unknown'), ('changed source', 'source_id', 'new-supplier'),
            ('counterfeit permission type', 'reviewed_actions', 1),
            ('pre-close release', 'published_utc', LATER + 'T21:59:59Z'),
            ('future release', 'published_utc', '9999-12-31T22:00:00Z'),
            ('wrong previous certificate', 'previous_certificate_sha256', '0' * 64)]:
        pin = case_bundle(tmp, later, metadata={field: value})
        execute(tmp, checks, title, False, 'demo', LATER, 'challenge', pin)
    pin = case_bundle(tmp, later, prices=p.replace(b'100.00,', b'100.01,', 1))
    execute(tmp, checks, 'tiny unannounced change to first session', False, 'demo', LATER,
            'challenge', pin, 'Prior history revised')
    pin = case_bundle(tmp, later, prices=p.replace(b'GOOGL,', b'NVDA,', 1))
    execute(tmp, checks, 'symbol duplication', False, 'demo', LATER, 'challenge', pin, 'columns')
    pin = case_bundle(tmp, later, prices=p.replace(b'2026-07-20,', b'2026-07-17,', 1))
    execute(tmp, checks, 'date duplication', False, 'demo', LATER, 'challenge', pin, 'Session or width')
    pin = case_bundle(tmp, later, dates=later['Sessions.csv'].replace(b'2026-07-19,CLOSED\n', b''))
    execute(tmp, checks, 'missing weekend calendar row', False, 'demo', LATER, 'challenge', pin,
            'include every day')
    pin = case_bundle(tmp, later, dates=later['Sessions.csv'].replace(b'2026-07-03,CLOSED', b'2026-07-03,OPEN'))
    execute(tmp, checks, 'holiday marked open', False, 'demo', LATER, 'challenge', pin, 'Calendar conflicts')
    fake = dict(kind='provided', source_id='test-publisher', calendar_id='test-calendar',
                permission='private-research', previous_certificate_sha256=None)
    pin = case_bundle(tmp, later, metadata=fake, prices=p.replace(b'100.00,', b'100.000,', 1)
                      .replace(b'\n', b'\r\n'), provided=True)
    execute(tmp, checks, 'reformatted invented data with replaced metadata', False, 'import', LATER,
            'challenge', pin, 'invented example')
    execute(tmp, checks, 'invented later', True, 'demo', LATER, 'later', pins['later'])
    execute(tmp, checks, 'stale earlier file', False, 'demo', SEED, 'seed', pins['seed'])
    execute(tmp, checks, 'repeat update', False, 'demo', LATER, 'later', pins['later'])
    replay = execute(tmp, checks, 'replay earlier cutoff', True, 'replay', SEED, 'later', pins['later'])
    a, b = (json.loads((d / 'Summary.json').read_bytes()) for d in
            [tmp / 'reports' / 'demo' / SEED, tmp / replay['folder']])
    for key in ('as_of', 'through_as_of_lf_sha256', 'session_count', 'metrics_sha256',
                'breadth', 'market', 'coverage', 'instruments'):
        check(a[key] == b[key], f'Future observations changed {key}')
    for name, pin in saved(tmp).items():
        check(digest((HERE / name).read_bytes()) == pin, f'Delivered report mismatch for {name}')
    delivered = saved(tmp)
    check(len(delivered) == 12, 'Unexpected original report set')

    for multiple, name in [('0.75001', 'negative'), ('1.24999', 'positive')]:
        isolated = tmp / name
        pin = case_bundle(isolated, later, prices=change_last(p, 'SPY', multiple),
                          metadata={'previous_certificate_sha256': None, 'published_utc': LATER+'T22:00:00Z'})
        execute(isolated, checks, f'{name} move just inside threshold', True, 'demo', LATER, 'challenge', pin)

    # Only damage a temporary reproduction. A change must block later work and remain visible there.
    path = tmp / 'reports' / 'demo' / SEED / 'Daily.md'
    path.write_bytes(path.read_bytes() + b'changed\n')
    execute(tmp, checks, 'prior snapshot changed', False, 'replay', SEED, 'later', pins['later'],
            'Earlier report changed')
    return {'tests': len(checks), 'accepted': list(checks.values()).count('recorded'),
            'withheld': list(checks.values()).count('withheld'), 'cases': checks,
            'delivered': delivered, 'archive_pin': intake.ARCHIVE_PIN, 'original_scan': intake.SAVED_PIN,
            'dependencies': intake.PINS, 'fixture_certificates': pins, 'replay_prefix_identical': True,
            'code': {name: digest((HERE / name).read_bytes()) for name in
                     ('intake.py', 'daily_markdown.py', 'invented.py', 'verify.py', 'Protocol.md')},
            'new_supplied_market_sessions': 0, 'orders': 0}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument('--seal', action='store_true', help='Create the initial local evidence file once')
    args = parser.parse_args()
    with TemporaryDirectory(dir=HERE) as tmp:
        result = run_tests(Path(tmp))
    raw = (json.dumps(result, sort_keys=True, indent=2) + '\n').encode('ascii')
    dest = HERE / 'Evidence.json'
    if args.seal:
        with dest.open('xb') as f:
            f.write(raw)
    check(dest.read_bytes() == raw, 'Delivery differs from sealed evidence')
    print(json.dumps({k: result[k] for k in ['tests', 'accepted', 'withheld', 'replay_prefix_identical']}))
