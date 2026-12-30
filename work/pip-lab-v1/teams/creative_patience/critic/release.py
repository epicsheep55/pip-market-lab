"""Recheck annual definitions, all fixed-schedule removals and review links."""
from pathlib import Path
from collections import defaultdict,Counter
from datetime import datetime,timezone
import sys,re
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from oracle import text,table,ROOT,hashfile,save

assert sys.version_info[:2]==(3,12) and __debug__
for f in ['FixtureReceipt','Challenge','Attrition']:
    for n,h in text(HERE/(f+'.json'))['sha256'].items():
        assert hashfile(HERE/n)==h,n
cap=table(HERE/'RefusalHistory.csv')
standard,higher=({r['basket'] for r in cap if r['cost']==x} for x in ('standard','stress'))
assert standard<=higher
key=lambda r:tuple(r[k] for k in ('window','cost','mode','basket'))
by_name=defaultdict(Counter)
by_year=defaultdict(Counter)
for r in table(ROOT/'Sales.csv'):
    by_name[key(r)][r['ticker']]+=int(r['net'])
    by_year[key(r)][r['exit'][:4]]+=int(r['net'])
all_omits=table(ROOT/'AllOmissions.csv')
assert len({(*key(r),r['ticker']) for r in all_omits})==len(all_omits)==7920
for r in all_omits:
    n=r['ticker']
    vals=by_name[key(r)]
    assert n in r['basket'].split('+') and int(r['contribution'])==vals[n]
    assert int(r['net_without_ticker'])==sum(v for k,v in vals.items() if n!=k)
for r in table(HERE/'YearCheck.csv'):
    years=by_year[key(r)]
    annual=[years[str(y)] for y in (range(2020,2024) if r['window']=='early' else range(2024,2027))]
    assert int(r['net'])==sum(annual)
    assert int(r['without_highest_calendar_year'])==sum(sorted(annual)[:-1])
    assert int(r['without_highest_year_with_sales'])==sum(sorted(years.values())[:-1])
    assert int(r['published_without_positive_year'])==sum(sorted(annual+[0])[:-1])
review=(HERE/'Review.md').read_text(encoding='utf-8')
links=re.findall(r'\]\((.*?)\)',review)
assert all((HERE/name).is_file() for name in links)
report=HERE/'Receipt.json'
files=[p.name for p in HERE.iterdir() if p.is_file() and p!=report]+['../AllOmissions.csv']
save('Receipt.json',dict(task='PIP-178 independent challenge',
    utc=text(report)['utc'] if report.exists() else datetime.now(timezone.utc).isoformat(),
    blocked_baskets=len(standard|higher),standard_and_higher=len(standard&higher),
    higher_only=len(higher-standard),omissions=len(all_omits),links=len(links),
    sha256={f:hashfile(HERE/f) for f in files}))
print('Verified',len(files),'files',len(links),'links',len(all_omits),'asset omissions')
