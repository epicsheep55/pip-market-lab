"""PIP-304. Read one pinned local archive and model fractional liquidation balances."""
from datetime import datetime, UTC
from hashlib import sha256
from io import BytesIO
import json
import math
from pathlib import Path
from statistics import median
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
INIT, BILL = 40_000, 4_000
COST = {'base':(.002, .0005), 'stress':(.005, .002)}
SCHEDULES = [(180,120), (120,60), (240,120)]
HORIZONS = [12,16,120,126,180,240]
CORNERS = {'value':(15,31), 'growth':(3,19), 'weak':(12,28), 'cheapGrowthWeak':(0,16)}
PORTS = {**CORNERS, 'mix':tuple(range(32))}
STRATS = [*PORTS,'drift']
DATES = [f'{y}{m:02d}' for y in range(1963,2027) for m in range(1,13) if 196307<=y*100+m<=202610]
JAN = {int(d[:4]):i for i,d in enumerate(DATES) if d.endswith('01')}

def sha(path):
    return sha256(Path(path).read_bytes()).hexdigest()

def now():
    return datetime.now(UTC).isoformat()

def dump(path, obj):
    with (HERE/path).open('x', encoding='utf8') as out:
        json.dump(obj, out, indent=2, ensure_ascii=False, allow_nan=False)

def header():
    labels=[]
    for m in (1,2):
        for b in range(1,5):
            for o in range(1,5):
                if b in (1,4) and o in (1,4):
                    labels.append(('SMALL' if m==1 else 'BIG') + (' LoBM' if b==1 else ' HiBM') + (' LoOP' if o==1 else ' HiOP'))
                else:
                    labels.append(f'ME{m} BM{b} OP{o}')
    return ['']+labels

def parse_value(x, count):
    if not x.strip():
        return None
    n = float(x)
    if not math.isfinite(n) or n in (-99.99,-999):
        return None
    if count:
        return int(n) if n>0 and n.is_integer() else None
    return n/100 if n > -100 else None

def parse(lines,title,count=False):
    positions=[n for n,l in enumerate(lines) if l.strip()==title]
    if len(positions)!=1:
        raise ValueError('Duplicate or missing table')
    start=positions[0]+1
    if [x.strip() for x in lines[start].split(',')] != header():
        raise ValueError('Unexpected label')
    data=[]
    dates=[]
    for line in lines[start+1:]:
        if not line.strip():
            break
        dt,*values=line.strip().split(',')
        if len(values)!=32:
            raise ValueError('Wrong row width')
        data.append([parse_value(x,count) for x in values])
        dates.append(dt)
    if dates != DATES:
        raise ValueError('Calendar mismatch')
    return data

def read_archive(path):
    info=json.loads((HERE/'Source.json').read_bytes())
    raw=Path(path).read_bytes()
    if sha256(raw).hexdigest() != info['zip_sha256']:
        raise ValueError('Wrong archive fingerprint')
    with ZipFile(BytesIO(raw)) as z:
        if z.namelist()!=[info['member']]:
            raise ValueError('Unrecognized members')
        csv=z.read(info['member'])
    if sha256(csv).hexdigest()!=info['csv_sha256']:
        raise ValueError('Wrong CSV fingerprint')
    lines=csv.decode('latin1').splitlines()
    if '202610 CRSP' not in lines[0]:
        raise ValueError('Unexpected vintage')
    returns=parse(lines,'Average Value Weighted Returns -- Monthly')
    counts=parse(lines,'Number of Firms in Portfolios', True)
    valid=[None not in r and None not in c for r,c in zip(returns,counts,strict=True)]
    def size_summary(members, lo=0, hi=len(DATES)):
        ns=[sum(row[k] for k in members) for row in counts[lo:hi] if all(row[k] is not None for k in members)]
        return dict(n=len(ns), minimum=min(ns),median=median(ns),maximum=max(ns)) if ns else dict(n=0)
    summary=dict(months=len(DATES),first=DATES[0],last=DATES[-1],cells=len(DATES)*32,
                 missing_returns=sum(x.count(None) for x in returns),
                 missing_counts=sum(x.count(None) for x in counts),
                 invalid_months=valid.count(False),
                 first_half_year_excluded=6,
                 firms={name:size_summary(index) for name,index in PORTS.items()},
                 firms_jan2016_june2026={name:size_summary(index,JAN[2016],JAN[2016]+126) for name,index in PORTS.items()})
    return [r if v else None for r,v in zip(returns,valid,strict=True)], summary

def choices(data, horizon, era='all'):
    years=[y for y,j in JAN.items() if y>=(2000 if era=='later' else 1964)]
    complete=[y for y in years if JAN[y]+horizon<=len(data)]
    usable=[y for y in complete if None not in data[JAN[y]:JAN[y]+horizon]]
    return usable, dict(n=len(usable),skipped=len(complete)-len(usable),truncated=len(years)-len(complete),
                        first_possible=min(complete,default=None),last_possible=max(complete,default=None))

def exposure(rows, name):
    if name in PORTS:
        k=PORTS[name]
        return [sum(r[i] for i in k)/len(k) for r in rows]
    if name!='drift':
        raise KeyError(name)
    # Equal initial exposure. Proportional sales and common charges do not change group weights.
    ret=[]
    units=[1.0]*32
    for row in rows:
        prev=sum(units)
        units=[u*(1+r) for u,r in zip(units,row,strict=True)]
        ret.append(sum(units)/prev-1)
    return ret

def initial(cost):
    c,_=COST[cost]
    return INIT*(1-c)/(1+c)

def net(gross,cost):
    _,d=COST[cost]
    return [(1+r)*(1-d) for r in gross]

def grow(gross,cost):
    w=initial(cost)
    peak=INIT
    decline=1-w/INIT
    series=[]
    for f in net(gross,cost):
        w *= f
        series.append(w)
        peak=max(peak,w)
        decline=max(decline,1-w/peak)
    return series,decline

def lose_one(gross):
    if len(gross)%12:
        raise ValueError('Full saving years only')
    paths=list(range(0,len(gross),12))
    prod=lambda j: math.prod(1+x for x in gross[j:j+12])
    j=max(paths,key=prod)
    return (gross[:j]+[0.]*12+gross[j+12:]) if prod(j)>1 else gross.copy()

def spend(saved,factors,wait,indexed=False):
    w=saved
    cash=0.
    paid=0
    low=saved
    streak=0
    for i,f in enumerate(factors):
        scale=1.03**((wait+i)/12) if indexed else 1.
        if w >= (INIT+BILL)*scale:
            payment=BILL*scale
            w-=payment
            paid+=1
            cash+=payment
            if i==streak:
                streak+=1
        w*=f
        low=min(w,low)
    full=(paid==len(factors))
    keep=full and w>=saved*(1.03**(len(factors)/12) if indexed else 1.)
    return dict(saved=saved, paid=paid, full=full, retained=keep,
                end=w, profit=w+cash-saved, below=w<INIT, consecutive=streak,
                **({} if indexed else dict(floor=full and low>=INIT,joint=keep and low>=INIT,unimpaired=full and low>=saved,
                                         low=low,all_floor=low>=INIT)))

def ceiling(saved,factors):
    # W_i = a minus b times a constant dollar payment, after i months.
    # Each pre-return payment, month end and the last savings test impose an upper bound.
    if not factors or any(x<=0 for x in factors):
        raise ValueError('Invalid return factors')
    a,b=saved,0.
    cap=math.inf
    for f in factors:
        cap=min(cap,(a-INIT)/(b+1))
        a*=f
        b=(b+1)*f
        cap=min(cap,(a-INIT)/b)
    keep=min(cap,(a-saved)/b)
    return dict(capacity=max(keep,0.),zero=keep<0,spend_capacity=max(cap,0.),floor_impossible=cap<0)

def account(gross,cost,wait,stress_year=True):
    saving=gross[:wait]
    saved=grow(saving,cost)[0][-1]
    factors=net(gross[wait:],cost)
    row=spend(saved,factors,wait)
    row.update(ceiling(saved,factors))
    if (row['capacity']>=BILL)!=row['joint'] or (row['spend_capacity']>=BILL)!=row['floor']:
        raise ArithmeticError('Ceiling check')
    indexed=spend(saved,factors,wait,True)
    row.update(indexed_full=indexed['full'],indexed_retained=indexed['retained'])
    if stress_year:
        omitted=grow(lose_one(saving),cost)[0][-1]
        shock=spend(omitted,factors,wait)
        row.update(best_year_full=shock['full'],best_year_retained=shock['retained'],
                   best_year_joint=shock['joint'], best_year_saved=omitted)
    return row
