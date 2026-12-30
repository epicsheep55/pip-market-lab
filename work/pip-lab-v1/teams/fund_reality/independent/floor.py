"""Independent strictly easier diagnostic. Preserves the original decision."""
import json, sys
from math import prod, ceil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from rebuild_v2 import HERE, digest
assert sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and __debug__
ROOT=HERE.parent
PRIOR=ROOT.parent/'profitable_companies'
def read(p): return json.loads(p.read_text(encoding='utf-8-sig'))
src=read(ROOT/'Factors.json')
ref=read(HERE/'Rebuilt.json')
result={}
for symbol in ('IJS','IJR'):
    result[symbol]={}
    for name,bump in [('central',0),('favorable',1)]:
        seq=[(v+bump)/10000 for k in ('annual_2001_2010','annual_2011_2015','annual_2016_2025') for v in src[symbol][k]]
        total=40000*prod(seq[:15])
        need=0
        for v in reversed(seq[15:]):
            need=48000+need/v
        assert need>total
        if not bump:
            assert abs(ref[symbol]['payment']['zero/history']['discountedBills']-need)<1e-7
        wallet=need
        for v in seq[15:]:
            wallet=(wallet-48000)*v
            assert wallet > -1e-7
        assert abs(wallet)<1e-7
        result[symbol][name]={'saved':total,'required':need,'gap':need-total,'highest_month':4000*total/need}
s=read(PRIOR/'independent'/'Drawdown.json')['small/180/120/later/value/base']
y=read(PRIOR/'Spending.json')['180/120/later/value/base']
assert s['n']==s['below']==y['n']==2 and s['full']==0 and s['skipped']==0
assert (y['first_possible'],y['last_possible'])==(2000,2001)
options=[k for k in range(120) if 0<=2*s['median_paid']-k<=119]
out={'bills_outer':[min(options),max(options)],'end_below_40000':True,'month_ceiling_upper':ceil(s['max_capacity']*100)/100}
assert read(ROOT/'Results.json')['archived']['small_2001_derived']==out
result['small_archive']=out
result['hashes']={p.name:digest(p) for p in [Path(__file__),HERE/'FloorPlan.md',ROOT/'Factors.json',PRIOR/'independent'/'Drawdown.json',PRIOR/'Spending.json']}
text=json.dumps(result,sort_keys=True,indent=2)+'\n'
target=HERE/'Floor.json'
if target.exists(): assert target.read_text(encoding='utf-8')==text
else: target.write_text(text,encoding='utf-8')
print(text)
