"""Run the frozen PIP-254 comparison. Python 3.12 -B."""
import csv, json, sys
from datetime import datetime, timezone
from market import ROOT, NAMES, D, sha, verify, check, load
from ledger import CAPITAL, RATES, ZERO, Book, MissingSale

PAPER = 'SPY QQQ AI Mix Trend Relative'.split()
MAIN = PAPER+['Cash','Adaptive','Equal','Matched']
OMIT = {n:[n] for n in NAMES} | {'Coins':NAMES[4:], 'Companies':NAMES[2:4]}
CORE = ('market.py','ledger.py','study.py','Plan.md','Sources.json')

def utc():
    return datetime.now(timezone.utc).isoformat()

def record(name,item):
    (ROOT/name).write_text(json.dumps(item,indent=2,ensure_ascii=False)+'\n',encoding='utf8',newline='\n')

def dump(name, rows):
    with (ROOT/name).open('w',newline='',encoding='utf8') as f:
        writer = csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)

def sleeves(g):
    positive = [int(v>0) for v in g]
    relative = [int(v>max(g[0],0)) for v in g]
    return {'SPY':(10,0,0,0,0,0),'QQQ':(0,10,0,0,0,0),'AI':(8,0,1,1,0,0),
            'Mix':(8,0,0,0,1,1),'Trend':(6*positive[0],2*positive[1],0,0,positive[4],positive[5]),
            'Relative':(0,6*positive[1],*relative[2:])}

def fraction(v,n):
    return tuple(D(x)/n for x in v)

def select(month, cost, digits, histories):
    rows = {p:fraction(digits[p],10) for p in PAPER}
    rows['Cash'] = (ZERO,)*6
    total = tuple(map(sum,zip(*digits.values())))
    rows['Equal'] = fraction(total,60)
    warm = len(histories['SPY'])<7
    if warm:
        scores = {p:'' for p in PAPER}
        picks = ['Equal','Equal']
        rows['Adaptive'] = rows['Equal']
    else:
        scores = {p:(histories[p][-1]-histories[p][-7])/histories[p][-7] for p in PAPER}
        picks = sorted([p for p in PAPER if scores[p]>0],key=scores.get,reverse=True)[:2]
        picks += ['Cash']*(2-len(picks))
        numerator = tuple(sum(digits[p][j] for p in picks if p!='Cash') for j in range(6))
        rows['Adaptive'] = fraction(numerator,20)
    slots = 2-picks.count('Cash')
    rows['Matched'] = fraction((x*slots for x in total),120)
    for p in ['Adaptive','Equal']:
        for omit,names in OMIT.items():
            rows[p+'_no_'+omit] = tuple(w if asset not in names else ZERO for asset,w in zip(NAMES,rows[p]))
    return rows,dict(cost=cost,month=month,first=picks[0],second=picks[1],**scores)

def signals(calendar,cost):
    ledgers = {p:Book('Long',p,cost,'Keep',calendar[0].start) for p in PAPER}
    histories = {p:[CAPITAL] for p in PAPER}
    schedule, picks = [], []
    for i,m in enumerate(calendar):
        # Selection precedes all current-month fills and all marks used to update the scores.
        weights, chosen = select(m.id,cost,sleeves(m.growth),histories)
        schedule.append(weights)
        picks.append(chosen)
        for p,b in ledgers.items():
            b.cycle(m,weights[p],i==len(calendar)-1)
            histories[p].append(b.previous)
    for b in ledgers.values():
        b.finish()
    return schedule,picks,histories

def study():
    verify()
    freeze = {f:sha(ROOT/f) for f in CORE}
    pin = ROOT/'Freeze.json'
    if pin.exists():
        check(json.loads(pin.read_text('utf8'))['hashes']==freeze,'Use a new run for any change')
    else:
        record('Freeze.json',dict(utc=utc(),hashes=freeze))
    calendar = load()
    spans = {'Long':(0,78), 'Early':(0,48), 'Late':(48,78)} | {m.id:(i,i+12) for i,m in enumerate(calendar[:-11])}
    accounts,months,orders,targets,chosen,failures = [],[],[],[],[],[]
    for cost in RATES:
        try:
            schedule,picks,histories = signals(calendar,cost)
        except MissingSale as e:
            record('Withheld.json',dict(utc=utc(),reason='ranking invalidated '+str(e)))
            raise
        chosen.extend(picks)
        targets.extend(dict(cost=cost,month=m.id,policy=p,**dict(zip(NAMES,w)))
                       for m,r in zip(calendar,schedule) for p,w in r.items())
        for span,(a,z) in spans.items():
            for p in (schedule[0] if span=='Long' else MAIN):
                for mode in ('Keep','Draw'):
                    b = Book(span,p,cost,mode,calendar[a].start)
                    try:
                        for i in range(a,z):
                            b.cycle(calendar[i],schedule[i][p],i==z-1)
                        result = b.finish()
                    except MissingSale as e:
                        failures.append(dict(**b.key,completed_months=len(b.rows),reason=str(e)))
                        continue
                    if p in PAPER and mode=='Keep' and span=='Long':
                        check([r['economic'] for r in b.rows]==histories[p][1:],'shadow path changed')
                    accounts.append(result)
                    months.extend(b.rows)
                    orders.extend(b.tickets)
    check(len(accounts)+len(failures)==2864,'missing scenario')
    tables = {'Targets.csv':targets,'Picks.csv':chosen,'Accounts.csv':accounts,'Months.csv':months,'Trades.csv':orders}
    for f,rows in tables.items():
        dump(f,rows)
    record('Run.json',dict(utc=utc(),python=sys.version.split()[0],freeze=sha(pin),
                           files={f:dict(sha256=sha(ROOT/f),rows=len(rows)) for f,rows in tables.items()},
                           missing_required_marks=0,withheld=failures,
                           rejected_buys=sum(r['refused'] for r in accounts)))
    print((ROOT/'Run.json').read_text('utf8'))

if __name__=='__main__':
    study()
