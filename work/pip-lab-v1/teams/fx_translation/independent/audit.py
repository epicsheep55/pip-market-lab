"""PIP-268 independent calculation. Read local sources only. Use Python 3.12 -B."""
import csv
import datetime as dt
import hashlib
import io
import json
import math
import pathlib
import sys
import zipfile
from collections import defaultdict
from fractions import Fraction as Q

HERE = pathlib.Path(__file__).resolve().parent
LAB = HERE.parents[2]
US = LAB / 'multi_asset'
PAY = LAB / 'teams/compound_pay'
ARCHIVE = HERE.parent / '.private/eurofxref-hist.zip'
LOCK = HERE / 'AuditLock.json'
RESULT = HERE / 'Independent.json'
INITIAL, GOAL = 40000, 4000
DATE0 = '2015-12-31'
DATE1 = '2026-06-30'
COSTS = {'zero': (0, Q(1)), 'base': (5, Q(199, 200)), 'stress': (15, Q(99, 100))}
MONTHS = [f'{2016+i//12}-{i%12+1:02d}' for i in range(126)]
SOURCES = [pathlib.Path(__file__).resolve(), HERE.parent/'Plan.md', US/'Adjusted.csv',
           US/'results/Months.csv', PAY/'Months.csv']

def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()

def save(path, obj):
    data = json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False,
                      default=lambda x: float(x) if isinstance(x, Q) else str(x)) + '\n'
    if path.exists():
        assert path.read_text('utf8') == data, f'Preserve original {path}'
    else:
        with path.open('x', encoding='utf8', newline='\n') as out:
            out.write(data)

def loadrows(path):
    with path.open(encoding='utf8', newline='') as stream:
        yield from csv.DictReader(stream)

def sourcechecks():
    assert sys.version_info[:2] == (3,12) and sys.flags.dont_write_bytecode
    assert sha(SOURCES[2]) == '09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58'
    assert sha(SOURCES[3]) == '2f82ec430d1dfe687d6a0dc44aab4047151c79c7cc25fdb2b6e972624a30545b'
    assert sha(SOURCES[4]) == '33c40b98d5866ef083842b33ed0b0b188d82dd6d8f6bb1737139a16b5d3e6ddc'
    digests = {p.relative_to(LAB).as_posix():sha(p) for p in SOURCES}
    if LOCK.exists():
        assert json.loads(LOCK.read_text('utf8'))['sources'] == digests
    else:
        assert sys.argv[1:] == ['freeze']
        save(LOCK, {'sources':digests, 'utc':dt.datetime.now(dt.UTC).isoformat()})

def examine_dates():
    sessions = defaultdict(list)
    days = [row['Date'] for row in loadrows(SOURCES[2]) if DATE0 <= row['Date'] <= DATE1]
    assert days == sorted(set(days)) and days[0] == DATE0 and days[-1] == DATE1
    for d in days:
        assert dt.date.fromisoformat(d).weekday() < 5
        sessions[d[:7]].append(d)
    assert list(sessions) == [DATE0[:7], *MONTHS]
    assert min(len(sessions[m]) for m in MONTHS) > 5
    return sessions

def cross_rates():
    out = {}
    with zipfile.ZipFile(ARCHIVE) as z:
        names = [f for f in z.namelist() if f.lower().endswith('.csv')]
        assert len(names)==1
        with z.open(names[0]) as src:
            rows = csv.reader(io.TextIOWrapper(src, encoding='utf-8-sig', newline=''))
            fields = [field.strip().upper() for field in next(rows)]
            day, usd, ils = [fields.index(x) for x in ('DATE','USD','ILS')]
            for row in rows:
                stamp = row[day].strip()
                if not DATE0 <= stamp <= DATE1:
                    continue
                assert dt.date.fromisoformat(stamp).isoformat()==stamp and stamp not in out
                # Buy euros with one dollar, then convert that euro amount to shekels.
                euros_per_dollar = 1/Q(row[usd].strip())
                shekels_per_euro = Q(row[ils].strip())
                assert min(euros_per_dollar, shekels_per_euro) > 0
                out[stamp] = euros_per_dollar * shekels_per_euro
    return out

def net(amount, rate, cost):
    fixed, keep = COSTS[cost]
    return max(0, amount-fixed) * rate * keep

def required(amount_ils, rate, cost):
    # Integer-cent binary search gives an exact minimal spend without rounding division.
    def covers(cents):
        return net(Q(cents,100),rate,cost) >= amount_ils
    l,h = 0, GOAL*100
    while not covers(h):
        h *= 2
    while h > l+1:
        m = (h+l)//2
        if covers(m):
            h = m
        else:
            l = m
    assert covers(h) and not covers(h-1)
    return Q(h,100)

def row_set(path, name, cost, mode, start):
    rows = [r for r in loadrows(path) if r.get('start', MONTHS[0])==start and
            (r['strategy'],r['cost'],r['mode'])==(name,cost,mode)]
    assert [r['month'] for r in rows] == MONTHS[MONTHS.index(start):]
    prev = Q(INITIAL)
    gains = payments = Q(0)
    for r in rows:
        assert abs(Q(r['opening'])-prev)<Q('1e-7')
        paid = Q(r['paid'])
        gain = Q(r.get('net') or r['gain'])
        now = Q(r['closing'])
        assert min(paid,now,Q(r['fees'])) >= 0 and abs(now+paid-prev-gain)<Q('1e-7')
        if mode=='retain':
            assert paid == 0
        gains += gain
        payments += paid
        prev = now
    assert abs(gains-(prev+payments-INITIAL))<Q('1e-6')
    return rows

def retained(name, cost, fx, session, target):
    path = SOURCES[4 if name=='fixed_no_nvda' else 3]
    rows = row_set(path,name,cost,'retain',MONTHS[0])
    def value(month, dollars):
        d = session[month][-1]
        return None if d not in fx else dollars*fx[d]
    prev = value(DATE0[:7],INITIAL)
    monthly = []
    for r in rows:
        m = r['month']
        now = value(m,Q(r['closing']))
        usd = Q(r['closing'])-Q(r['opening'])
        ils = None if prev is None or now is None else now-prev
        monthly.append((m,usd,ils))
        prev = now
    def metrics(series):
        priced = [row for row in series if row[2] is not None]
        return dict(months=len(series), matched=len(priced), lost_usd=sum(x<0 for m,x,y in series),
                    goal_usd=sum(x>=GOAL for m,x,y in series),
                    lost_ils=sum(y<0 for m,x,y in priced), goal_ils=sum(y>=target for m,x,y in priced),
                    usd_up_ils_down=sum(x>0>y for m,x,y in priced),
                    usd_down_ils_up=sum(y>0>x for m,x,y in priced),
                    worst_ils=min(priced,key=lambda a:a[2]) if priced else None,
                    missed=[m for m,x,y in series if y is None])
    initial = value(DATE0[:7],INITIAL)
    end = Q(rows[-1]['closing'])
    return dict(dollars=end, shekels=prev, dollar_gain=end-INITIAL, shekel_gain=prev-initial,
                versus_flat_cross=prev-end*fx[DATE0], total_usd=end/INITIAL-1,
                total_ils=prev/initial-1, annual_usd=math.pow(end/INITIAL,12/126)-1,
                annual_ils=math.pow(prev/initial,12/126)-1,
                net_at_end={k:net(end,fx[DATE1],k) for k in COSTS},
                all=metrics(monthly), year_one=metrics(monthly[:12]), next_114=metrics(monthly[12:]),
                from_2021=metrics(monthly[60:]))

def payouts(cost, start, fx, sessions, target):
    rows = row_set(SOURCES[4],'fixed_ai',cost,'delayed',start)
    transfers = []
    active = False
    activation = None
    for i,r in enumerate(rows):
        m, p = r['month'],Q(r['paid'])
        if not active and Q(r['opening']) >= 160000:
            active = True
            activation = (i,sessions[rows[i-1]['month']][-1],Q(r['opening']))
        assert int(r['eligible'])==int(active) and 0 <= p <= GOAL
        if p:
            assert active and r['pay_date']==sessions[m][3]
            transfers.append((p, r['pay_date'], sessions[m][4]))
    result = dict(months=len(rows), terminal_dollars=Q(rows[-1]['closing']),
                  terminal_shekels=Q(rows[-1]['closing'])*fx[DATE1],
                  total_paid=sum(p for p,d,t in transfers), full=sum(p==GOAL for p,d,t in transfers),
                  partial=sum(p<GOAL for p,d,t in transfers), zero=len(rows)-len(transfers),
                  missing_pay=[d for p,d,t in transfers if d not in fx],
                  missing_send=[t for p,d,t in transfers if t not in fx],
                  eligible=sum(int(r['eligible']) for r in rows))
    if activation:
        idx, day, money = activation
        result.update(wait=idx, activation_day=day, activation_value_usd=money,
                      activation_value_ils=money*fx[day] if day in fx else None,
                      balance_change_usd=result['terminal_dollars']-money,
                      gain_after_activation_usd=result['terminal_dollars']-money+result['total_paid'])
    for timing in ('pay','next'):
        for k in COSTS:
            series = [(p,d if timing=='pay' else t) for p,d,t in transfers]
            priced = [(p,d,net(p,fx[d],k),required(target,fx[d],k)) for p,d in series if d in fx]
            fills = [x for _,_,x,_ in priced]
            needs = [n for _,_,_,n in priced]
            assert all((x>=target)==(p>=n) for p,d,x,n in priced)
            total = sum(fills)
            result[timing+'_'+k] = dict(priced=len(priced), met=sum(x>=target for x in fills),
                        total_ils=total, min_ils=min(fills,default=None), max_ils=max(fills,default=None),
                        min_needed=min(needs,default=None), max_needed=max(needs,default=None),
                        deficit_without_carry=sum(max(0,target-x) for x in fills),
                        total_gap=target*len(priced)-total,
                        final_date_error=sum(net(p,fx[DATE1],k) for p,d,x,n in priced)-total,
                        outside_record=[d for p,d in series if d not in fx])
    return result

def main():
    sourcechecks()
    if sys.argv[1:]==['freeze']:
        return
    assert sys.argv[1:]==['score']
    fx, sessions = cross_rates(), examine_dates()
    assert DATE0 in fx and DATE1 in fx
    target = Q(math.floor(GOAL*100*fx[DATE0]+Q(1,2)),100)
    assert net(0,fx[DATE0],'base')==net(5,fx[DATE0],'base')==0
    assert net(4000,Q(1),'base')==Q('3975.025')
    assert required(GOAL,Q(1),'zero')==GOAL
    summary = dict(archive_sha256=sha(ARCHIVE), opening_ils=INITIAL*fx[DATE0], basket_ils=target,
                   closing_cash_ils=INITIAL*fx[DATE1], unmatched_month_ends=[sessions[m][-1]
                    for m in MONTHS if sessions[m][-1] not in fx],
                   retained={},payouts={}, scenarios={})
    for name in ('cash','fixed_ai','spy','qqq','blend','fixed_no_nvda'):
        for cost in (['standard'] if name=='fixed_no_nvda' else ['standard','stress']):
            summary['retained'][name+'_'+cost] = retained(name,cost,fx,sessions,target)
    for start, cost in [('2016-01','standard'),('2016-01','stress'),('2021-01','standard')]:
        summary['payouts'][start+'_'+cost] = payouts(cost,start,fx,sessions,target)
    for change in (-20,-10,0,10,20):
        summary['scenarios'][change] = {k: required(GOAL,Q(100+change,100),k) for k in COSTS}
    save(RESULT,summary)
    print(f'Independent outputs saved with SHA-256 {sha(RESULT)}')

if __name__=='__main__':
    main()
