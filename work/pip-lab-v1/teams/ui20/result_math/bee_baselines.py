"""Recount only actual BeeBots hourly observations. Use integer cents throughout."""
from pathlib import Path
from decimal import Decimal as D
from datetime import datetime
import csv,json,hashlib

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
src=LAB/'teams/beebots/beebots-30-days-hourly.csv'
raw=src.read_bytes()
digest=hashlib.sha256(raw).hexdigest()
assert digest=='c386975811f3778b38692fc05649b710bef02dc04eab9f31fde84c99f8b04308'
rows=list(csv.DictReader(raw.decode().splitlines()))
times=[r['hour_utc'] for r in rows]
assert len(times)==len(set(times))==632 and times==sorted(times)
assert int((datetime.fromisoformat(times[-1])-datetime.fromisoformat(times[0])).total_seconds()/3600)==720
report={'source_sha256':digest,'unit':'integer cents, UTC','observed':632,'unobserved':89,
        'first_utc':times[0],'last_utc':times[-1],'series':{}}

for name in ['breezy','bizzy','boozy','total']:
    series=[D(r[name+'_usd'])*100 for r in rows]
    prices=[int(n) for n in series]
    assert series==prices
    nominal=99900 if name=='total' else 33300
    def compare(base):
        above=[t for t,v in zip(times,prices) if v>base]
        result=dict(baseline=base,above=len(above),equal=prices.count(base),below=sum(v<base for v in prices),
                    first_above=above[0] if above else None,last_above=above[-1] if above else None,
                    last_minus_base=prices[-1]-base,peak_minus_base=max(prices)-base,
                    pct_observed_above=round(100*len(above)/632,6),
                    pct_peak_change=round((max(prices)-base)*100/base,6),
                    pct_last_change=round((prices[-1]-base)*100/base,6))
        assert result['above']+result['equal']+result['below']==632
        return result
    data=dict(first=prices[0],last=prices[-1],peak=max(prices),peak_utc=times[prices.index(max(prices))],
              trough=min(prices),trough_utc=times[prices.index(min(prices))],nominal=compare(nominal),
              first_mark=compare(prices[0]))
    report['series'][name]=data
    print(name, data['peak'], data['peak_utc'], [(key,data[key]['above'],data[key]['equal'],data[key]['below']) for key in ['nominal','first_mark']])
out=HERE/'Bee-baselines.json'
data=(json.dumps(report,indent=2)+'\n').encode()
if not out.exists():
    with out.open('xb') as f:f.write(data)
assert out.read_bytes()==data
