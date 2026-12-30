"""Check the PIP-246 evidence and preserve a local inventory."""
import datetime as dt
import json
import re
from pathlib import Path
import sys
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from compare import verified, records
from study import read, sha, freeze, pack, require

verified()
summary = json.loads(read(HERE/'results/Summary.json'))
require(sha(read(HERE/'summarize.py')) == summary['summary_code'], 'summary code')
for table,digest in summary['tables'].items():
    require(sha(read(HERE/'results'/(table+'.csv')))==digest, 'summary table')
weights = {}
for row in records('Weights'):
    key = row.pop('key')
    if key in ('prior', 'prior_spy_filter', 'prior_cash_filter'):
        weights.setdefault(key, []).append(row)
require(len(weights['prior'])==126 and weights['prior']==weights['prior_spy_filter']==weights['prior_cash_filter'], 'thresholds')
n = 0
for md in HERE.rglob('*.md'):
    for f in re.findall(r'\]\(([^)]+)\)', read(md).decode('utf-8')):
        if f.startswith('https:'):
            continue
        link = (md.parent/f).resolve()
        require(link.is_file() or (f.endswith('/') and (link/'README.md').is_file()), f'bad link {md.name} {f}')
        n += 1
tickets = records('TicketAudit')
skips = sum(int(r['no_funding']) for r in tickets)
require(len(tickets)==294 and skips==11 and not any(int(r['missing_prices']) for r in tickets), 'tickets')
require(sum(int(r['no_funding']) for r in tickets if r['cost']=='standard')==4, 'standard tickets')
require(not any(int(r['no_funding']) for r in tickets if r['strategy'] in ('prior','GOOGL+NVDA')), 'named skips')
receipt = HERE/'Handoff.json'
files = {p.relative_to(HERE).as_posix():sha(read(p)) for p in HERE.rglob('*') if p.is_file() and p!=receipt}
timestamp = json.loads(read(receipt))['verified_utc'] if receipt.exists() else dt.datetime.now(dt.timezone.utc).isoformat()
summary = dict(files=files, local_links=n, unpriced=0, unfunded_buys=skips, verified_utc=timestamp)
print('PIP-246', freeze(receipt,pack(summary)), len(files), 'files', n, 'links')
