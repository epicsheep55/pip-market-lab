"""Rerun the cooldown arithmetic from the extracted leaders. Standard library only."""
from pathlib import Path
import sys,json,csv,io,hashlib
from fractions import Fraction as Q
from statistics import mean
DIR=Path(__file__).resolve().parent
def read(k):
    p=DIR/k
    if not(p==p.resolve() and p.parent==DIR):raise ValueError('file path')
    return p.read_bytes()
def check(v):
    if not v:raise ValueError('record mismatch')
def recalc():
    names=set()
    for line in read('SHA256SUMS.txt').decode('utf8').splitlines():
        h,p=line.split('  ',1)
        check(Path(p).name==p and p not in names)
        check(hashlib.sha256(read(p)).hexdigest()==h)
        names.add(p)
    check({'Summary.json','Starts.csv','Picks.csv','repeat_math.py','verify.py'}<=names)
    print('Verified',len(names),'file fingerprints.')
    if sys.implementation.name!='cpython' or sys.version_info[:2]!=(3,12):
        raise RuntimeError('The random number comparison uses CPython 3.12.')
    import repeat_math as m
    d=json.loads(read('Summary.json'));z=d['model'];q=d['proof']
    g=m.tag(z['history'],z['teams'])
    check(z['outcomes']==g)
    v=m.evaluate(g)
    check(v==z['analysis'])
    slots=list(csv.DictReader(io.StringIO(read('Starts.csv').decode('utf-8-sig'))))
    rows=list(csv.DictReader(io.StringIO(read('Picks.csv').decode('utf-8-sig'))))
    check(len(slots)==len(g)==z['last']-8)
    mapped={(int(r['start']),r['category']):r for r in rows}
    check(len(mapped)==len(rows))
    terms={r['start']:r for r in q['terms']}
    benefit=[]
    for event,summary in zip(g,slots):
        j=event['start'];leaders=event['rows']
        check(j==int(summary['start'])and summary['state']==event['state'])
        selection=[];control=[]
        for leader in leaders:
            line=mapped.pop((j,leader['category']))
            check(line['symbol']==leader['base']+leader['quote'] and int(line['yes'])==leader['yes'])
            check(line['rule']==('skip'if leader['repeat']else'keep'))
            if event['state']!='priced':continue
            price=100*(Q(line['to_bid'])*499/(Q(line['ask'])*500)-1)
            check(float(price)==float(line['net_pct']))
            (selection if line['rule']=='skip'else control).append(price)
        if event['state']!='priced':
            check(not summary['difference_pp'])
            continue
        amount=-sum(selection,Q(0))/len(leaders);benefit.append(amount)
        uniform=-mean(selection+control)*len(selection)/len(leaders)
        delta=amount-uniform
        entry=terms.pop(j)
        check(float(amount)==float(summary['difference_pp']))
        check(float(delta)==entry['relative']==float(summary['vs_random_pp']))
        if selection and control:
            check((mean(control)-mean(selection))*len(selection)*len(control)/len(leaders)**2==delta)
        else:check(delta==0)
    check(not mapped and not terms)
    check((float(mean(benefit)) if benefit else None)==v['total']['change'])
    print(len(g),'scheduled starts,',len(benefit),'complete populated starts,',len(rows),'leaders')
    print('Returns and simulated schedules matched. No order is authorized.')
if __name__=='__main__':recalc()
