"""Create a portable private page of rounded diagnostics with no raw prices."""
from pathlib import Path
import csv
import json
import math
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import study as s

def read(name):
    with (HERE/name).open('r',encoding='ascii',newline='') as fp:
        return list(csv.DictReader(fp))

def marked(dates, values, name):
    fixed, rate = s.COSTS['standard']
    legs = [row for row in read('Trades.csv') if row['strategy']==name and row['cost']=='standard']
    months = [row for row in read('Months.csv') if row['strategy']==name and row['cost']=='standard']
    entries, exits = {r['entered']:r for r in legs}, {r['sold']:r for r in legs}
    first, final = dates.index(s.LO), dates.index(s.HI)
    result, unrounded = {}, {}
    last, peak, deepest, closed = s.START, s.START, 0., 0
    open_leg = None
    for j in range(first, final+1):
        day, price = dates[j], values['SPY'][j]
        if day in entries:
            s.require(open_leg is None and abs(last-float(entries[day]['opening']))<1.e-5,'entry')
            open_leg = (last-fixed)/(1+rate)/price
        now = last if open_leg is None else open_leg*price*(1-rate)-fixed
        if day in exits:
            s.require(open_leg is not None and abs(now-float(exits[day]['cash']))<1.e-5,'exit')
            open_leg = None
            closed += 1
        peak = max(peak, now)
        fall = 1-now/peak
        deepest = max(fall, deepest)
        result[day] = [round(now*100),round((now-last)*100),round(fall*10000),round(deepest*10000),
                       int(open_leg is not None),closed]
        unrounded[day] = now
        if dates[j+1][:7] != day[:7]:
            m = months.pop(0)
            s.require(m['month']==day[:7] and abs(float(m['closing'])-now)<1e-5 and
                      abs(float(m['drawdown'])-deepest)<1.e-10,'monthly reconciliation')
        last = now
    s.require(not months and open_leg is None and closed == len(legs), 'final liquidation')
    return result, unrounded

def generate():
    receipt = HERE/'Receipt.json'
    s.require(s.digest(receipt)=='4d2b5a79cad27da3ab5266b11fb0ce29e2537d72b592505afa1ffc9c1efd40af','receipt')
    manifest = json.loads(receipt.read_bytes())
    for path, sha in {**manifest['outputs'],'study.py':manifest['script']}.items():
        s.require(s.digest(HERE/path)==sha,path)
    dates, values, _ = s.inputs()
    observations = read('Daily.csv')
    accounts = [marked(dates,values,k) for k in ('breadth','spy')]
    result = []
    for i,(d,r) in enumerate(zip(dates,observations,strict=True)):
        s.require(d==r['date'],'date labels')
        items = []
        for key in s.INDEX:
            raw = values[key]
            change = lambda n: round(10000*(raw[i]/raw[i-n]-1)) if i>=n else None
            mean = round(10000*(200*raw[i]/math.fsum(raw[i-199:i+1])-1)) if i>=199 else None
            items.append([change(1), change(21), mean, int(r[key]) if r[key] else None])
        count = int(r['above']) if r['above'] else None
        pair = [a[0][d] for a in accounts] if s.LO<=d<=s.HI else None
        gap = round((accounts[0][1][d]-accounts[1][1][d])*100) if pair else None
        direction = ([sum(values[k][i]>values[k][i-1] for k in s.INDEX),
                      sum(values[k][i]<values[k][i-1] for k in s.INDEX)] if i else [0,0])
        result.append([d, count, items, pair, direction, gap])
    s.require(len(result)==2902 and sum(r[3] is not None for r in result)==2637,'row counts')
    return json.dumps(result,separators=(',',':'),allow_nan=False,ensure_ascii=True)

if __name__=='__main__':
    frame = HERE/'template.html'
    body = frame.read_text('utf-8')
    s.require(body.count('@@DATA@@')==1,'page template')
    content = body.replace('@@DATA@@',generate()).encode('utf-8')
    dest = HERE/'Daily.html'
    s.require(dest.resolve()==dest,'output path')
    if '--verify' in sys.argv[1:]:
        s.require(dest.read_bytes()==content,'dated page changed')
    else:
        dest.write_bytes(content)
    print('Verified sessions 2902, marked sessions 2637, checked month closes 252',s.digest(dest))
