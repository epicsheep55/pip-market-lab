"""Private local values for the headless page test. Prints no source levels."""
import csv
import hashlib
import json
import math
from pathlib import Path
import sys

TEAM = Path(__file__).resolve().parents[1]
BASE = TEAM.parents[1] / 'multi_asset'
sys.path.insert(0, str(BASE / 'vendor'))
import pyarrow.parquet as pq
import pyarrow as pa

def check(ok, message):
    if not ok:
        raise ValueError(message)

def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()

def table(path):
    with path.open(encoding='ascii', newline='') as f:
        return list(csv.DictReader(f))

def load():
    check(sys.version_info[:2] == (3,12) and sys.flags.isolated and sys.dont_write_bytecode, 'Python 3.12 -B -I')
    check(pa.__version__ == '20.0.0' and Path(pa.__file__).is_relative_to(BASE/'vendor'), 'PyArrow source')
    check(digest(TEAM/'Receipt.json') == '4d2b5a79cad27da3ab5266b11fb0ce29e2537d72b592505afa1ffc9c1efd40af','receipt')
    receipt = json.loads((TEAM/'Receipt.json').read_bytes())
    check(digest(TEAM/'Seal.json') == receipt['protocol'],'protocol')
    seal = json.loads((TEAM/'Seal.json').read_bytes())
    for file, sha in receipt['outputs'].items():
        check(digest(TEAM/file) == sha, 'changed '+file)
    for name in ('Daily.parquet','Adjusted.csv'):
        check(digest(BASE/name) == seal['sha256'][name], 'changed '+name)
    daily = table(TEAM / 'Daily.csv')
    funds = table(BASE / 'Adjusted.csv')
    check(len(daily) == len(funds) == 2902, 'calendar')
    dates = [r['date'] for r in daily]
    check(dates == [f['Date'] for f in funds] == sorted(set(dates)), 'alignment')
    symbols = ['^GSPC','^IXIC','^DJI','^RUT']
    source = pq.ParquetFile(BASE/'Daily.parquet').read(columns=['Date',*symbols], use_threads=False)
    bydate = {r['Date'].date().isoformat():r for r in source.to_pylist()}
    out = [dict(date=d, indices=[]) for d in dates]
    for symbol in symbols:
        levels = [bydate[d][symbol] for d in dates]
        check(all(math.isfinite(x) and x>0 for x in levels), 'index levels')
        for i, here in enumerate(levels):
            rel = lambda n: 100*(here/levels[i-n]-1) if i>=n else None
            distance = 100*(here/(math.fsum(levels[i-199:i+1])/200)-1) if i>=199 else None
            above = None if distance is None else int(distance>0)
            check(daily[i][symbol] == (str(above) if i>=199 else ''), 'signal')
            out[i]['indices'].append([rel(1),rel(21),distance,above])
    for i,row in enumerate(out):
        row['above'] = None if i<199 else sum(x[3] for x in row['indices'])
        check(daily[i]['above'] == (str(row['above']) if i>=199 else ''),'total')
    start = dates.index('2016-01-04')
    end = dates.index('2026-06-30')
    for strategy in ('breadth','spy'):
        rows = [r for r in table(TEAM/'Trades.csv') if r['strategy']==strategy and r['cost']=='standard']
        months = {r['month']:r for r in table(TEAM/'Months.csv') if r['strategy']==strategy and r['cost']=='standard'}
        buys = {t['entered'] for t in rows}
        sales = {t['sold'] for t in rows}
        funds_available = high = previous = opening = 40000.
        qty = peak_loss = 0.
        closed = 0
        for i in range(start, end+1):
            d = dates[i]
            p = float(funds[i]['SPY'])
            if d in buys:
                check(qty==0 and funds_available>=25,'open position')
                qty = (funds_available-1)/1.0005/p
                funds_available = 0.
            if d in sales:
                check(qty>0,'sale')
                funds_available = qty*p*.9995 - 1
                qty = 0.
                closed += 1
            value = funds_available if not qty else qty*p*.9995 - 1
            high = max(high, value)
            drawdown = 1 - value/high
            peak_loss = max(peak_loss,drawdown)
            out[i][strategy] = dict(mark=value,day=value-previous,net=value-40000,month=value-opening,
                                    draw=drawdown*100,worst=peak_loss*100,invested=qty>0,closed=closed)
            previous = value
            if d[:7] != dates[i+1][:7]:
                r = months.pop(d[:7])
                for field, target in [('closing',value),('net',value-opening),('drawdown',peak_loss)]:
                    check(abs(float(r[field])-target)<1e-6,'inconsistent month '+d)
                opening = value
        check(not months and qty==0,'monthly coverage')
    return out

if __name__=='__main__':
    rows = load()
    if sys.argv[1:]==['--internal']:
        print(json.dumps(rows,allow_nan=False,separators=(',',':')))
    else:
        print('Validated dates',len(rows),'portfolio marks',2*sum('breadth' in r for r in rows))
