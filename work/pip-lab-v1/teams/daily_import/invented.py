"""Two wholly invented bundles. No archive or remote services are read."""
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIRST = date(2025, 7, 1)
HOLIDAYS = set('2025-07-04 2025-09-01 2025-11-27 2025-12-25 2026-01-01 2026-01-19 '
               '2026-02-16 2026-04-03 2026-05-25 2026-06-19 2026-07-03'.split())
HEADER = 'Date,COST,EEM,EFA,GLD,GOOGL,IEF,IWM,JNJ,JPM,KO,NVDA,QQQ,SPY,WMT,XLB,XLE,XLF,XLI,XLK,XLP,XLU,XLV,XLY,XOM'


def manufactured(i, k):
    cents = 10000 + k * 337 + (k % 7 - 2) * i + ((k + 3) * i) % 131
    return f'{cents // 100}.{cents % 100:02}'


def build(last, previous=None):
    prices, calendar = [HEADER], ['Date,Status']
    d = FIRST
    while d <= last:
        opened = d.weekday() < 5 and str(d) not in HOLIDAYS
        calendar.append(f"{d},{'OPEN' if opened else 'CLOSED'}")
        if opened:
            prices.append(f'{d},' + ','.join(manufactured(len(prices) - 1, k) for k in range(24)))
        d += timedelta(days=1)
    p, s = [('\n'.join(rows) + '\n').encode('ascii') for rows in (prices, calendar)]
    cert = dict(schema='pip248-v1', kind='invented', source_id='invented-prices',
                calendar_id='invented-calendar', permission='invented-only', venue='US-equity-session',
                basis='USD-split-and-distribution-adjusted-close', reviewed_actions=True,
                new_splits=False, revisions=False, independent_calendar=True, first=str(FIRST),
                last=str(last), published_utc=f'{last}T22:30:00Z', prices_sha256=sha256(p).hexdigest(),
                sessions_sha256=sha256(s).hexdigest(), previous_certificate_sha256=previous)
    c = (json.dumps(cert, sort_keys=True, indent=2) + '\n').encode('ascii')
    return {'Prices.csv': p, 'Sessions.csv': s, 'Certification.json': c}


def fixtures(root=HERE):
    previous = None
    results = {}
    for label, last in [('seed', date(2026, 7, 17)), ('later', date(2026, 7, 20))]:
        blobs = build(last, previous)
        folder = root / 'fixtures' / label
        folder.mkdir(exist_ok=True, parents=True)
        if folder.resolve() != folder or folder.is_junction() or folder.is_symlink():
            raise ValueError('Fixture directory must be local and direct')
        for filename, data in blobs.items():
            path = folder / filename
            if not path.exists():
                with path.open('xb') as f:
                    f.write(data)
            if path.is_symlink() or not path.is_file() or path.read_bytes() != data:
                raise ValueError('Fixture exists and differs')
        previous = sha256(blobs['Certification.json']).hexdigest()
        results[label] = previous
    return results


if __name__ == '__main__':
    print(json.dumps(fixtures(), sort_keys=True))
