"""Pure illustrative arithmetic. No application imports, market reads or order functions."""
from dataclasses import dataclass, asdict
from pathlib import Path
import itertools, hashlib, json, csv

BASE = Path(__file__).parent
SOURCE = BASE.parent / 'teams' / 'feasible_review'
DEPOSITS = {165: 754475, 170: 767350}
ACCOUNTS = ('none', 'target', 'bridge_only', 'both')
RATES = (9995, 10000, 10005)
TARGETS = (420000, 620000, 820000)
FEES = (50000, 20000, 5000)
# One microdollar = 100000 counts. Cent SOL price times lamports has these units.
Q = 100000
MAXIMUM = 820000 * Q
FLOOR = 420000 * Q
FULL = 5000000
NETWORK = 50000
SCALE = 10 ** 6

def ceil(n,d): return -(-n//d)
def pin(p): return hashlib.sha256(p.read_bytes()).hexdigest()

@dataclass(frozen=True, slots=True)
class Case:
    price: int
    rate: int
    plan: int
    width: int
    created: str
    fee: int = NETWORK
    measure: bool = True

def amounts(case):
    p,r,t,w,a,f,m = (case.price, case.rate, case.plan, case.width,
                    case.created, case.fee, case.measure)
    if any(type(n) is not int for n in (p,r,t,w,f)) or type(m) is not bool:
        raise TypeError('integer amounts and a measurement flag required')
    if not (100 <= p <= 11000 and r in RATES and t in TARGETS and w in DEPOSITS
            and a in ACCOUNTS and f in FEES):
        raise ValueError('outside the study')
    low, high = min(r,10000) * 10, max(r,10000) * 10
    start = ceil(FLOOR,low)
    target = t * 10000 // r
    room = (MAXIMUM-(NETWORK+FULL)*p)//high
    if room < start:
        return {'state':'preliminary'}
    preliminary = min(room, max(start,target))
    measured = m and target > preliminary
    hold = DEPOSITS[w]+DEPOSITS[165] if measured else FULL
    size = min((MAXIMUM-(NETWORK+hold)*p)//high, max(start,target))
    setup = (DEPOSITS[w] if a in ('target','both') else 0)
    setup += (DEPOSITS[165] if a in ('bridge_only','both') else 0)
    debit = size*high
    cost = debit+(f+setup)*p
    if not (start <= size <= 820000 and size*low >= FLOOR and cost <= MAXIMUM):
        return {'state':'amount'}
    # R*low >= .95*debit + (entry fee + sale allowance)*price
    ret95 = ceil(95*debit+100*(f+NETWORK)*p,100*low)
    # R*low > .85*cost + NETWORK*price. Both independent marks must also exceed this.
    stop = 85*cost+100*NETWORK*p
    retstop = stop//(100*low)+1
    margin = 97*size*low - stop
    return {'state':'possible' if margin>0 else 'stop', 'floor_raw':start,
            'converted_target_raw':target,'initial_raw':preliminary,'measured':int(measured),
            'reserve_lamports':hold,'final_raw':size,'changed_from_screen':int(size!=t),
            'actual_deposit_lamports':setup,'low_principal_1e10':size*low//10,
            'debit_1e10':debit//10,'cost_1e11':cost,'reverse_95_min_raw':ret95,
            'reverse_stop_min_raw':retstop,'above_mark_1e13':stop,'margin_1e13':margin,
            'necessary_reverse_raw':max(ret95,retstop) if margin>0 else None}

def fixture_check():
    out = []
    for filename in ('Main.csv','Bridge-only.csv'):
        file = SOURCE/filename
        with file.open(newline='',encoding='utf-8') as src:
            for row in csv.DictReader(src):
                c = Case(6000,int(row['usd_per_usdc_1e4']),int(row['target_micro']),
                         int(row['target_bytes']),row['created'],NETWORK,row['sizing']=='measured_if_cut')
                v = amounts(c)
                if c in out or v['state'] not in ('possible','stop'):
                    raise ValueError('duplicate or outside grid')
                for key, value in v.items():
                    if key=='state':
                        assert int(row['upper_mark_permits'])==int(value=='possible')
                    elif key in ('cost_1e11','above_mark_1e13','margin_1e13'):
                        k={'cost_1e11':'total_cost_1e10',
                           'above_mark_1e13':'independent_mark_must_exceed_1e12',
                           'margin_1e13':'mark_margin_1e12'}[key]
                        assert int(row[k])*10==value,(key,c)
                    else:
                        assert (int(row[key]) if row[key] else None)==value,(key,c)
                out.append(c)
    assert len(out)==144
    return sum(amounts(c)['state']=='possible' for c in out)

def boundaries():
    groups=[]
    for r,t,w,a,f in itertools.product(RATES,TARGETS,DEPOSITS,ACCOUNTS,FEES):
        last=None
        changes=[]
        n=0
        for price in range(100,11001):
            s=amounts(Case(price,r,t,w,a,f))
            state=s['state']
            if last!=state:
                changes.append([price,state])
            if state=='possible': n+=1
            last=state
        groups.append({'rate':r,'plan':t,'width':w,'created':a,'fee':f,
                       'possible':n,'changes':changes})
    assert len(groups)==216
    return groups

def report():
    if not __debug__: raise RuntimeError('checks must be enabled')
    paths=[BASE/'Plan.md',Path(__file__),SOURCE/'Main.csv',SOURCE/'Bridge-only.csv']
    pins={i.name:pin(i) for i in paths}
    permitted=fixture_check()
    baseline=[dict(example=asdict(c),result=amounts(c)) for c in (
        Case(6000,r,t,w,a,NETWORK,m)
        for r,t,w,a,m in itertools.product(RATES,TARGETS,DEPOSITS,ACCOUNTS,(False,True)))]
    groups=boundaries()
    assert {i.name:pin(i) for i in paths}==pins
    doc={'pins':pins,'examples':baseline,'example_possible':permitted,'grid':groups,
         'range':[100,11000],'cent_checks':len(groups)*10901,'orders':0}
    evidence=(json.dumps(doc,sort_keys=True,indent=1)+'\n').encode()
    p=BASE/'Bounds.json'
    if p.exists():
        if p.read_bytes()!=evidence: raise RuntimeError('earlier evidence differs')
    else:
        with p.open('xb') as h:h.write(evidence)
    print(pin(p),len(baseline),permitted,doc['cent_checks'])
    for g in groups:
        if g['rate']==10000 and g['fee']==50000 and g['created'] in ('target','both'):
            print(g['width'],g['plan'],g['created'],g['possible'],g['changes'])

if __name__=='__main__': report()
