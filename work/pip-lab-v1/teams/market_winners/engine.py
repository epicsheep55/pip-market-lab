"""Private summary replay for PIP-291. No network access and no return series emitted."""
from __future__ import annotations
from collections import Counter
import csv
from dataclasses import dataclass
import hashlib
import io
import json
from math import fsum, isfinite, prod
from pathlib import Path
from statistics import median
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
START, PAY = 40000, 4000
COST = {'free':(0,0,0), 'matched':(.002,.001,.001),
        'base':(.002,.001,.0002), 'stress':(.005,.005,.0005)}
HEADERS = {'VW':'Value Weight Returns -- Monthly',
           'EW':'Average Equal Weighted Returns -- Monthly',
           'count':'Number of Firms in Portfolios'}
FIELDS = ['', 'Lo PRIOR'] + [f'PRIOR {i}' for i in range(2,10)] + ['Hi PRIOR']
CALENDAR = tuple(f'{year:04d}-{month:02d}' for year in range(1927,2027) for month in range(1,13)
                 if (year,month)<=(2026,10))
RECENT = CALENDAR.index('2016-01')
BREAKS = ((1927,1949),(1950,1974),(1975,1999),(2000,2026))
KIND = ('top','blend','drift')

def sha(data):
    return hashlib.sha256(data).hexdigest()

def load_json(name):
    return json.loads((HERE/name).read_bytes())

def extract(lines, name, dates=CALENDAR):
    """Require one complete labelled block. Return diagnostics with cell positions only."""
    locs=[i for i,s in enumerate(lines) if s.strip()==HEADERS[name]]
    if len(locs)!=1:
        raise ValueError({'block':name,'occurrences':len(locs)})
    j=locs[0]+1
    rows=csv.reader(lines[j:])
    if [s.strip() for s in next(rows)]!=FIELDS:
        raise ValueError({'header':name})
    observed=[]
    table=[]
    bad=[]
    for row in rows:
        if not row or not any(s.strip() for s in row):
            break
        mo=row[0].strip()
        date=mo[:4]+'-'+mo[4:]
        observed.append(date)
        vals=[]
        if len(row)!=11:
            bad.append([date,'column_count'])
            continue
        for k,s in enumerate(row[1:],start=1):
            try:
                value=float(s)
                if not isfinite(value) or value in (-99.99,-999):
                    raise ValueError
                if name=='count':
                    if value<1 or not value.is_integer():
                        raise ValueError
                    vals.append(int(value))
                else:
                    if value<=-100:
                        raise ValueError
                    vals.append(value/100)
            except ValueError:
                bad.append([date,k])
        table.append(tuple(vals))
    if tuple(observed)!=tuple(dates) or bad:
        raise ValueError({'block':name,'absent':sorted(set(dates)-set(observed)),
                          'duplicates':sorted(m for m,c in Counter(observed).items() if c>1),
                          'unexpected':sorted(set(observed)-set(dates)),
                          'out_of_order':observed!=sorted(observed), 'bad_cells':bad})
    return tuple(table)

def load_file(path):
    meta=load_json('Source.json')
    data=Path(path).read_bytes()
    if sha(data)!=meta['zip_sha256']:
        raise ValueError('Version changed. A new run is required.')
    with ZipFile(io.BytesIO(data)) as z:
        f,=z.infolist()
        assert f.filename==meta['member'] and f.file_size==meta['csv_bytes']
        raw=z.read(f)
        assert sha(raw)==meta['csv_sha256']
    lines=raw.decode('latin1').splitlines()
    return {key:extract(lines,key) for key in HEADERS}

def range_stats(values):
    return dict(min=min(values),median=median(values),max=max(values))

def counts(rows):
    values=[row[-1] for row in rows]
    totals=[sum(row) for row in rows]
    return dict(leader_firms=range_stats(values),
                all_firms=range_stats(totals),
                leader_fraction=range_stats([n/t for n,t in zip(values,totals)]),
                flat_ticket_1usd_open_and_close_as_pct_of_40k=range_stats([2*n/START*100 for n in values]),
                equal_allocation_at_40k_before_fees=range_stats([START/n for n in values]),
                equal_allocation_at_8_before_fees=range_stats([8/n for n in values]),
                months_equal_top_all_at_least_25_at_40k=sum(n*25<=START for n in values),
                months_equal_top_all_at_least_1_at_8=sum(n<=8 for n in values),
                months=len(rows))

def decline(path):
    peak=START
    high=0
    draw=0
    for j,v in enumerate(path,1):
        if v>peak:
            peak,high=v,j
        hit=1-v/peak
        if hit>draw:
            draw=hit
            span=high,j
    return draw, *(span if draw else (0,0))

def reinvest(table, strategy, cost, start=0, length=186):
    c,top_drag,other_drag=COST[cost]
    carry=1-(top_drag if strategy=='top' else other_drag)
    entry=START*(1-c)/(1+c)
    rows=table[start:start+length]
    capital=entry
    path=[]
    gains=[]
    if strategy=='drift':
        slices=[entry/10]*10
        for row in rows:
            slices=[v*(1+r)*carry for v,r in zip(slices,row)]
            path.append(fsum(slices))
    else:
        for row in rows:
            gross=row[-1] if strategy=='top' else fsum(row)/10
            capital*=(1+gross)*carry
            path.append(capital)
            gains.append(gross)
    return path,gains

def omission(gains,k):
    """Removing positive months scales all wealth after the saving endpoint."""
    return 1/prod(1+r for r in sorted((r for r in gains if r>0),reverse=True)[:k])

def spend(path, save, scale=1., length=60):
    """Proportional sales preserve drift weights. Reuse the no-withdrawal return path."""
    post=path[save:save+length]
    if len(post)!=length:
        raise ValueError('Incomplete spending horizon')
    initial=path[save-1]*scale
    low=initial
    cash=initial
    paid=0
    first_skip=None
    streak=0
    for index,growth in enumerate(post,1):
        if cash>=START+PAY:
            paid+=1
            if first_skip is None:
                streak+=1
            scale-=PAY/path[save+index-2]
        elif first_skip is None:
            first_skip=index
        cash=growth*scale
        if cash<0 or scale<0:
            raise ArithmeticError('Overdraft')
        low=min(low,cash)
    return dict(save_end=initial, paid=paid, withdrawn=paid*PAY, end=cash,
                first_miss=first_skip, initial_streak=streak, min_balance=low,
                profit=cash+paid*PAY-initial, all_paid=paid==length, kept_save=cash>=initial,
                above_floor=low>=START, below_at_end=cash<START)

def timeline(path, first=0, stop=None):
    """Window measured on carried net wealth. Output summary only."""
    stop=stop or len(path)
    before=START if not first else path[first-1]
    values=path[first:stop]
    changes=[b-a for a,b in zip([before]+values[:-1],values)]
    m=changes.index(min(changes))+first
    return dict(first=CALENDAR[RECENT+first],last=CALENDAR[RECENT+stop-1],
                months=len(changes), opening=before, end=values[-1], gain=values[-1]-before,
                monthly_mean=(values[-1]-before)/len(changes), negative=sum(v<0 for v in changes),
                hits=sum(v>=PAY for v in changes), worst=min(changes), worst_month=CALENDAR[RECENT+m])

def latest(path):
    out={key:timeline(path,a,b) for key,a,b in [
        ('first12',0,12),('first16',0,16),('later114',12,126),('last6',120,126),
        ('company',0,126),('extra4',126,130),('through_october',0,130)]}
    out['years']={str(2016+k):timeline(path,12*k,min(12*k+12,126)) for k in range(11)}
    return out

@dataclass
class Observation:
    i:int
    end:float
    draw:tuple
    drop1:float|None=None
    drop3:float|None=None

def peak_label(obs,month):
    return CALENDAR[obs.i+month-1] if month else 'launch'

def snapshot(rows,n):
    goal=START+PAY*n
    lo=min(rows,key=lambda r:r.end)
    hi=max(rows,key=lambda r:r.end)
    worst=max(rows,key=lambda r:r.draw[0])
    hits=[r.i for r in rows if r.end>=goal]
    episodes=[]
    for i in hits:
        if not episodes or i!=episodes[-1][1]+1:
            episodes.append([i,i])
        else:
            episodes[-1][1]=i
    result=dict(n=len(rows),target=goal,median=median(r.end for r in rows),
                hits=len(hits),losses=sum(r.end<START for r in rows),
                low=lo.end,low_start=CALENDAR[lo.i],high=hi.end,high_start=CALENDAR[hi.i],
                worst_draw=worst.draw[0], worst_draw_start=CALENDAR[worst.i],
                peak=peak_label(worst,worst.draw[1]),trough=peak_label(worst,worst.draw[2]),
                target_launch_runs=[[CALENDAR[a],CALENDAR[b]] for a,b in episodes])
    if rows[0].drop1 is not None:
        for label in ('drop1','drop3'):
            values=[getattr(r,label) for r in rows]
            result[label]=dict(median=median(values),hits=sum(v>=goal for v in values),
                               losses=sum(v<START for v in values))
    return result

def spend_stats(rows):
    full=[r for r in rows if r['all_paid']]
    return dict(n=len(rows), median_paid=median(r['paid'] for r in rows),
                mean_paid=fsum(r['paid'] for r in rows)/len(rows),
                minimum_paid=min(r['paid'] for r in rows),maximum_paid=max(r['paid'] for r in rows),
                missed=sum(60-r['paid'] for r in rows),never_paid=sum(r['paid']==0 for r in rows),
                all_paid=len(full), all_keep=sum(r['kept_save'] for r in full),
                all_floor=sum(r['above_floor'] for r in full),
                all_both=sum(r['above_floor'] and r['kept_save'] for r in full),
                all_end_above=sum(not r['below_at_end'] for r in full),
                end_below=sum(r['below_at_end'] for r in rows),
                median_save=median(r['save_end'] for r in rows),
                median_end=median(r['end'] for r in rows),
                median_profit=median(r['profit'] for r in rows),
                median_profit_if_full=median(r['profit'] for r in full) if full else None)

def eras(n):
    for a,b in BREAKS:
        yield f'{a}-{b}',[(i) for i in range(len(CALENDAR)-n+1)
                         if int(CALENDAR[i][:4])>=a and int(CALENDAR[i+n-1][:4])<=b]
    yield 'disjoint',list(range(0,len(CALENDAR)-n+1,n))
