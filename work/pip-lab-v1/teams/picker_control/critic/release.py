"""PIP-202 verify provenance, order-independent pair identity and report links."""
import csv,re
from collections import Counter
from pathlib import Path
from datetime import datetime,timezone
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from fixtures import ROOT,digest,read,save,check_runtime

check_runtime()
for receipt in ['FixtureReceipt.json','Adverse.json','Independent.json','Counterexamples.json']:
    for filename,h in read(HERE/receipt)['sha256'].items():
        assert digest(HERE/filename)==h,filename
comparisons=read(HERE/'Reconciliation.json')
for section,path in [('source_files',ROOT),('critic_files',HERE)]:
    for filename,h in comparisons[section].items():
        assert digest(path/filename)==h,filename


def paired(name):
    with (ROOT/name).open(encoding='utf-8',newline='') as f:
        return Counter(tuple(sorted(row.items())) for row in csv.DictReader(f))


original=paired('TradePairs.csv')
ordered=paired('TradePairsOrdered.csv')
assert original==ordered and ordered.total()==1146
links=re.findall(r'\]\((.*?)\)',(HERE/'Review.md').read_text(encoding='utf-8'))
assert all((HERE/name).is_file() for name in links)
out=HERE/'Receipt.json'
files=[p.name for p in HERE.iterdir() if p.is_file() and p!=out]+['../TradePairsOrdered.csv']
save(out.name,dict(task='PIP-202 independent challenge',
     utc=read(out)['utc'] if out.exists() else datetime.now(timezone.utc).isoformat(),
     links=len(links),same_pair_rows=ordered.total(),checked_fields=sum(comparisons['checked_fields'].values()),
     sha256={name:digest(HERE/name) for name in files}))
print('Verified',len(files),'file hashes',len(links),'links',ordered.total(),'paired trades')
