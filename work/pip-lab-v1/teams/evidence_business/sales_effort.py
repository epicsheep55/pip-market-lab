"""Additional stress after review. Read the original rows without changing them."""
import csv, json, io, sys
from fractions import Fraction as F
from math import floor
from hashlib import sha256
from pathlib import Path

ROOT=Path(__file__).resolve().parent
def cap(x):
    return floor(x*100)/100 if x>=0 else None
def render(name,payload):
    path=ROOT/name
    if '--verify' in sys.argv:
        assert path.read_bytes()==payload.encode('utf-8')
    else:
        path.write_bytes(payload.encode('utf-8'))
def sha(name):
    return sha256((ROOT/name).read_bytes()).hexdigest()

def compute(r):
    n=int(r['starts_month'])
    lag=int(r['lag_months'])
    hours=F(r['hours_batch'])
    refund=F(r['assumed_cash_batch'])
    after_fee=refund*F(9,80)
    cost=40+40*hours
    y1=((12-lag)*n*after_fee)-(12*(n*cost+215)+400)
    stress1=n*after_fee/4-215-n*cost/2
    extra_sales_effort=F(n,2)*(20+F(3,2)*40)
    stress2=stress1-extra_sales_effort
    assert y1==F(r['economic_y1'])
    introductions=n*5
    original=cap(min((y1-48000)/(12*introductions),(stress1-4000)/introductions))
    stricter=cap(min((y1-48000)/(12*introductions),(stress2-4000)/introductions))
    assert original==(float(r['max_extra_per_introduction_20pct']) if r['max_extra_per_introduction_20pct'] else None)
    assert stricter is None or stricter<=original
    return {**{k:r[k] for k in ('starts_month','hours_batch','lag_months','spend_millions','cash_per_million_usd')},
            "introductions_month":introductions,"extra_stress_sales_cost":int(extra_sales_effort),
            "stressed_month_original":float(round(stress1,2)),"stressed_month_fixed_sales":float(round(stress2,2)),
            "ceiling_original_20pct":original,"ceiling_fixed_sales_20pct":stricter}

with (ROOT/'Scenarios.csv').open(encoding='utf-8',newline='') as f:
    rows=[compute(r) for r in csv.DictReader(f)]
assert len(rows)==240
stream=io.StringIO()
writer=csv.DictWriter(stream, fieldnames=list(rows[0]),lineterminator='\n')
writer.writeheader()
writer.writerows(rows)
render('SalesEffort.csv',stream.getvalue())
idx=next(i for i,r in enumerate(rows) if r['starts_month']=='10' and r['hours_batch']=='6.5' and r['lag_months']=='2' and r['spend_millions']=='25.0' and r['cash_per_million_usd']=='1000.0')
assert rows[idx]['ceiling_fixed_sales_20pct']==18.32
result=dict(study='PIP-279',scope='Additional post-review sensitivity. No observed conversion or justified purchase.',
            cases=len(rows),both_hurdles_with_fixed_sales_effort=sum(r['ceiling_fixed_sales_20pct'] is not None for r in rows),
            illustration=rows[idx],sha256={name:sha(name) for name in ['SalesEffortPlan.md','Scenarios.csv','SalesEffort.csv','sales_effort.py']})
render('SalesEffort.json',json.dumps(result,indent=2)+'\n')
print(result)
