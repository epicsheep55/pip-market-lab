"""Read-only release verification after initial create. Original study only."""
import sys,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import HERE,check,encode,sha,raw,report,json,load
from isolate import signed
from perform import trials
from overlap import seal
from replay import INITIAL,M
from fractions import Fraction as Q
import csv,io
R='3dd0931069b1f203ded248306c958e94256d58f8ba2057eb534d4f36f189be29'
def obj(n):
    return json.loads(raw(HERE/n))
def identities():
    check(signed()==obj('IsolatedSeal.json')['inputs'] and seal()==obj('DiagnosticSeal.json'),'seal')
    check(trials()==20,'fixtures')
    check(sha(raw(HERE/'Run.json'))==R,'run')
    bound=obj('Run.json')['outputs']
    for n,d in bound.items():check(sha(raw(HERE/n))==d,n)
    check(obj('Agreement.json')['errors']==obj('Supplement.json')['disagreements']==0,'mapped agreement')
    check(obj('RawComparison.json')['disagreements']==6,'label record')
    check(obj('Supplement.json')['review']==obj('Agreement.json')['reviewer_run']==R,'ancestry')
    check(sha(raw(HERE/'Rolling.csv'))==obj('Rolling.json')['table'],'calendar rollup')
    links={}
    for n in ('Challenge.md','Overlap.md','Review.md'):
        doc=raw(HERE/n).decode('utf8')
        for dest in re.findall(r'\]\(([^)]+)\)',doc):
            path=(HERE/dest).resolve()
            check(path.is_relative_to(HERE.parents[2]) and path.is_file(),'bad link '+dest)
            links[dest]=sha(raw(path))
    doc=raw(HERE/'Review.md').decode('utf8').splitlines()
    table=[r.split('|')[1:-1] for r in doc if r.startswith('| 2020') or r.startswith('| January')]
    check(len(table)==4,'table')
    data={r['case']:r for r in csv.DictReader(io.StringIO(raw(HERE/'Summary.csv').decode()))}
    for i,row in zip(('early/20/liquid','early/50/liquid','later/20/liquid','later/50/liquid'),table,strict=True):
        t=obj('Economy.json')[i]['periods']['full']
        r=data[i]
        months=t['months']
        sign='+' if int(r['net'])>=0 else '−'
        expected=[r['ordinary'],f"${int(r['cost'])/M:,.2f}",f"${int(r['cash'])/M:,.2f}",
              f"{sign}${abs(int(r['net']))/M/months:,.2f}", f"{t['at_target']} / {months}", str(t['loss_months'])]
        check([q.strip() for q in row[2:]]==expected,'table numbers '+i)
    static=('Seal.json','Blocked.json','IsolatedSeal.json','Run.json','Agreement.json','RawComparison.json','MappedStatus.csv',
       'Reasons.csv','Supplement.json','SpanCheck.json','Rolling.json','Rolling.csv','Review.md','release.py',
       'DiagnosticSeal.json','cross.py','resolve.py','rolling.py','overlap.py','compare.py','isolate.py')
    stamps={n:sha(raw(HERE/n)) for n in static+tuple(sorted(bound))}
    return encode(dict(files=stamps,links=links,report_values=24))
if __name__=='__main__':
    record=identities()
    print(len(json.loads(record)['files']),len(json.loads(record)['links']),report('Release.json',record))
