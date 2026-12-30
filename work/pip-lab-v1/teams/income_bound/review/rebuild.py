"""Independent PIP-218 reader. All comparisons and path arithmetic use integers."""
import csv
from datetime import UTC, datetime
from fractions import Fraction
from hashlib import sha256
from itertools import product
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
TEAMS = HERE.parents[1]
START = 40000
MONTHS = [f"{2025 + (i+7)//12}-{1+(i+7)%12:02d}" for i in range(16)]
INPUTS = {
    'scale_question/Original.json': '1cba89d95487919a57d7409fc33591fe4449ccda5a6a941fafa0837540550288',
    'later_prices/Calendar.json': 'c67843d28fc3fdb35d997e28778fb335ffd215b926e95f48ba49c3c4145bd1cf',
    'moving_policy/Clock.json': '2cce3fcf9942b7ffcdcb0b426a5336dc0124785026ea2272be00443dc3489d09',
    'moving_policy/Receipt.json': '24fa15ad0cd81ce2caf2c94764c933a56b9ac430d6144547b4b8f7c325d1bc28',
    'moving_size/Receipt.json': '32486656dc737bbe07d13294f0f2214b776ad7421e488361a846accae6615d1f',
}
FIELDS = ('decision', 'symbol', 'entry', 'sale', 'reason', 'ratio_hex')


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def save(name, item, check_only=False):
    dest = HERE/name
    data = (json.dumps(item, indent=2, sort_keys=True, allow_nan=False)+'\n').encode('ascii')
    if not check_only and not dest.exists():
        with dest.open('xb') as out:
            out.write(data)
    require(dest.read_bytes() == data, name)
    return digest(dest)


def archive(path):
    return json.loads((TEAMS/path).read_bytes())


def seal_data():
    for name, desired in INPUTS.items():
        require(digest(TEAMS/name)==desired, name)
    pins = dict(INPUTS)
    for study in ('moving_size','moving_policy'):
        for table in ('Sales.csv','Monthly.csv'):
            name = study+'/'+table
            pins[name] = digest(TEAMS/name)
            require(pins[name] == archive(study+'/Receipt.json')['files'][table], name)
    return dict(sources=pins, method=digest(HERE/'Method.md'),
                implementation=digest(Path(__file__).resolve()), python=sys.version.split()[0])


def month(t):
    return datetime.fromtimestamp(t,UTC).strftime('%Y-%m')


def rounded_reference(study, events):
    def table(filename):
        with (TEAMS/study/filename).open(newline='',encoding='ascii') as f:
            return [row for row in csv.DictReader(f)
                    if row['case']=='moving' and row['rate']=='standard']
    rows = table('Sales.csv')
    closes = table('Monthly.csv')
    balance = START*10**6
    last = -1
    totals = {m:[] for m in MONTHS}
    segments = [0,0,0]
    bounds = ['2025-08','2026-02','2026-08','2026-12']
    for e, r in zip(events, rows, strict=True):
        require([str(v) for v in e]==[r[k] for k in FIELDS], 'calendar')
        d, name, buy, out, reason, hex_value = e
        require(last < d and d%21600==0 and d+3600==buy<=out and out%3600==0, 'time')
        part = next(i for i in range(3) if bounds[i]<=month(d)<=month(out)<bounds[i+1])
        segments[part]+=1
        last = out
        ratio = float.fromhex(hex_value)
        require(ratio.hex()==hex_value and 0<ratio<math.inf and reason in ('stop','time'), 'price')
        amount = (balance*31//4_000_000)*10_000
        require(0<amount and (amount+6200)*10<=balance, 'original funding')
        debit = amount+3100
        credit = int(amount*.998**2*ratio)-3100
        net = credit-debit
        want = [balance,amount,debit,credit,int(amount*ratio)-amount,net,balance+net]
        require(want==[int(r[k]) for k in ('opening','principal','debit','credit','gross','net','end')],
                'rounded ledger')
        totals[month(out)].append(net)
        balance += net
    require(segments==([124,124,83] if study=='moving_size' else [66,25,21]), 'source blocks')
    start = START*10**6
    for m, row in zip(MONTHS,closes,strict=True):
        net = sum(totals[m])
        require([m,start,net,len(totals[m]),start+net]==[row['month']]+
                [int(row[k]) for k in ('opening','net','n','end')], 'monthly reference')
        start += net
        require(start==int(row['cash_end'])+int(row['open_cost']), 'carry')
    require(start==balance, 'last close')
    return dict(segments=segments, missing=0, matched_months=len(closes),
                year_microdollars=int(closes[11]['end']), full_microdollars=balance)


def transition(ratio, share, paid):
    """All money variables except charges are integer numerators on a common denominator."""
    rn, rd = ratio
    sn, sd = share
    D = rd*250000*sd
    K = D + sn*(rn*(249001 if paid else 250000)-rd*250000)
    require(K>0, 'positive multiplier')
    return K, D, 31 if paid else 0


def extend(cells, basis, rule):
    k, d, charge = rule
    basis *= d
    skip = [v*d for v in cells]
    take = [v*k-charge*(basis//5000) for v in cells]
    updated = [skip[0]]+[max(x,y) for x,y in zip(skip[1:],take[:-1],strict=True)]+[take[-1]]
    return updated, basis


def selftest():
    checks = 0
    for paid in (False, True):
        for s in ((31,400),(1,10)):
            for r in product(((4,5),(1,1),(6,5)),repeat=4):
                cells, basis = [START],1
                for q in r:
                    cells,basis = extend(cells,basis,transition(q,s,paid))
                expected = [0]*5
                for flags in product((0,1),repeat=4):
                    x = Fraction(START)
                    for flag,pair in zip(flags,r,strict=True):
                        if flag:
                            value = x*Fraction(*s)
                            proceeds = value*Fraction(*pair)*(Fraction(998,1000) if paid else 1)**2
                            x = x-value+proceeds-(Fraction(62,10000) if paid else 0)
                    expected[sum(flags)] = max(x,expected[sum(flags)])
                    checks+=1
                require([Fraction(v,basis) for v in cells]==expected,'exhaustive synthetic count')
    return checks


def fixed(x, places=12):
    # Exact rounding to nearest, ties to even, for saved decimal displays only.
    z = round(x*(10**places))
    parts = divmod(abs(z),10**places)
    return ('-' if z<0 else '') + f'{parts[0]}.{parts[1]:0{places}d}'


def greedy(rows, share, paid):
    x, base, count = START, 1, 0
    for q in rows:
        k,d,c = transition(q,share,paid)
        base *= d
        attempt = x*k-c*(base//5000)
        x *= d
        if attempt>x:
            x = attempt
            count += 1
    return x,base,count


def root(rows, paid):
    # 0 fails. If one is insufficient, no unlevered share reaches the mark.
    scale = 10**12
    lo, hi = 0,scale
    def reaches(n):
        x,b,_ = greedy(rows,(n,scale),paid)
        return x>=88000*b
    if not reaches(hi):
        return None
    while hi-lo>1:
        mid=(lo+hi)//2
        if reaches(mid):
            hi=mid
        else:
            lo=mid
    require(not reaches(lo) and reaches(hi), 'threshold')
    return dict(fails=fixed(Fraction(lo,scale)),reaches=fixed(Fraction(hi,scale)))


def summarize(series, start, stop):
    sub = series[start:stop]
    best = max(sub,key=lambda row:row[2])
    delta = sub[-1][3]-sub[0][1]
    return dict(open=fixed(sub[0][1]), close=fixed(sub[-1][3]), net=fixed(delta),
                average=fixed(delta/len(sub)), count=sum(r[4] for r in sub),
                best=best[0],best_net=fixed(best[2]),four=sum(r[2]>=4000 for r in sub),
                reaches_average=delta>=4000*len(sub),negative=sum(r[2]<0 for r in sub),
                flat=sum(r[2]==0 for r in sub))


def compute(events,share,paid,sol):
    # Save a complete frontier for the count-constrained check. Use separate balances
    # for the baseline and perfect-skip paths. Preserve the original order.
    cells,basis = [START],1
    balance = [START,START]
    series = [[],[]]
    frontier = {}
    held = {}
    omitted = {}
    seen = []
    largest = [(0,None),(0,None)]
    for m in MONTHS:
        before = [Fraction(v,basis) for v in balance]
        count = [0,0]
        for e in events:
            if month(e[3])!=m:
                continue
            q = float.fromhex(e[5]).as_integer_ratio()
            seen.append(q)
            rule = transition(q,share,paid)
            cells,basis = extend(cells,basis,rule)
            k,d,c = rule
            for i in (0,1):
                old = balance[i]*d
                trade = balance[i]*k-c*(basis//5000)
                if i==0 or trade>old:
                    count[i]+=1
                    balance[i]=trade
                    win = Fraction(trade-old,basis)
                    if win>largest[i][0]:
                        largest[i] = win,len(seen)-1
                else:
                    balance[i]=old
            require(balance==[cells[-1],max(cells)], 'frontier check')
        for i in (0,1):
            after = Fraction(balance[i],basis)
            series[i].append([m,before[i],after-before[i],after,count[i]])
        if m not in ('2026-07','2026-11'):
            continue
        key = 'year' if m=='2026-07' else 'full'
        best = max(range(100,len(cells)), key=cells.__getitem__, default=None)
        frontier[key] = dict(eligible=best is not None, best_count=best,
                             best_end=fixed(Fraction(cells[best],basis)) if best is not None else None,
                             reaches=best is not None and cells[best]>=(88000 if key=='year' else 104000)*basis,
                             by_sales=[fixed(Fraction(v,basis)) for v in cells])
        mark = float.fromhex(sol[key]['ratio_hex']).as_integer_ratio()
        k,d,c = transition(mark,share,paid)
        held[key]=fixed(Fraction(START*k,d)-Fraction(c,5000))
        for i in (0,1):
            index = largest[i][1]
            remaining = [r for j,r in enumerate(seen) if j!=index]
            if i:
                x,b,n=greedy(remaining,share,paid)
            else:
                x,b,n=START,1,len(remaining)
                for q in remaining:
                    k,d,c=transition(q,share,paid)
                    b*=d
                    x=x*k-c*(b//5000)
            omitted[f'{key}_{i}'] = dict(omitted_index=index, count=n,close=fixed(Fraction(x,b)))
    require(len(seen)==len(events), 'all dates')
    result = dict(count_constraint=frontier, hold=held, without_best=omitted)
    for label,rows in zip(('all','skip'),series,strict=True):
        result[label]=dict(year=summarize(rows,0,12), next4=summarize(rows,12,16),
                           full=summarize(rows,0,16),
                           monthly=[[m,fixed(a),fixed(g),fixed(e),n] for m,a,g,e,n in rows])
    return result


def score():
    clock = archive('moving_policy/Clock.json')
    require(sum(rec['missing'] for rec in clock['coverage'].values())==0, 'coverage')
    original = [[e[key] for key in FIELDS] for e in archive('scale_question/Original.json')]
    original += archive('later_prices/Calendar.json')['events']
    monthly = [[e[key] for key in FIELDS] for e in clock['entries']]
    answer={}
    for name,events in [('moving_size',original),('moving_policy',monthly)]:
        output = answer[name] = {'published':rounded_reference(name,events)}
        initial=[float.fromhex(e[5]).as_integer_ratio() for e in events if month(e[3])<'2026-08']
        for cost,paid in (('free',False),('standard',True)):
            output[cost]={'year_threshold':root(initial,paid)}
            for pct,share in [('7.75',(31,400)),('10',(1,10))]:
                output[cost][pct]=compute(events,share,paid,clock['sol'])
    return answer


if __name__=='__main__':
    require(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode, 'Python 3.12 -B')
    cmd = sys.argv[1]
    require(cmd in ('freeze','run','repeat'),'command')
    meta=seal_data()
    meta['synthetic_subsets']=selftest()
    if cmd=='freeze':
        if not (HERE/'Seal.json').exists():
            meta['utc']=datetime.now(UTC).isoformat()
        else:
            meta['utc']=json.loads((HERE/'Seal.json').read_bytes())['utc']
        print('Seal',save('Seal.json',meta))
    else:
        evidence = json.loads((HERE/'Seal.json').read_bytes())
        meta['utc']=evidence['utc']
        require(save('Seal.json',meta,True)==sys.argv[2],'locked digest')
        key = save('Independent.json',score(),cmd=='repeat')
        print('Independent',key)
        print('Receipt',save('Receipt.json',dict(seal=sys.argv[2],results=key),cmd=='repeat'))
