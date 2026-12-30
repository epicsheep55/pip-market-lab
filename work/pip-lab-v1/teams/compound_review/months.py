"""PIP-207. Additional calculations for all displayed points and four growth-first timelines."""
import hashlib,json,sys
from decimal import Decimal as D, ROUND_HALF_UP, localcontext
from pathlib import Path
assert sys.version_info[:2]==(3,12) and __debug__
HERE=Path(__file__).resolve().parent
sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
def rounded(n):
    return str(n.quantize(D('.01'),rounding=ROUND_HALF_UP))
def read(name):
    return json.loads((HERE/name).read_bytes())
with localcontext() as ctx:
    ctx.prec=72
    goal=read('Reference.json')
    wait=read('Wait.json')
    assert goal['checker_sha256']==sha(HERE/'reference.py')
    assert wait['checker_sha256']==sha(HERE/'wait.py')
    paths={}
    for item in goal['horizons']:
        h=item['months']
        capital=D(40_000)
        balances=[capital*(D(1)+D(h)/10)**(D(i)/h) for i in range(h+1)]
        assert balances[-1]==item['ending_usd']
        profits=[x-y for x,y in zip(balances[1:],balances)]
        assert rounded(profits[0])==item['constant_rate_gains_usd']['first']
        assert rounded(profits[-1])==item['constant_rate_gains_usd']['last']
        assert next(i for i,p in enumerate(profits,1)if p>=4000)==item['constant_rate_gains_usd']['first_month_at_least_4000']
        paths[h]=dict(closes=[rounded(n) for n in balances],gains=[rounded(n) for n in profits],
                      coordinates=[float(n) for n in balances])
    timelines={}
    for row in wait['rate_examples']:
        r=D(row['rate_basis_points'])/10000
        yrs,mo=divmod(row['full_months_before_first_qualifying_month'],12)
        text=' '.join(f"{i} {unit}"+('s' if i!=1 else '') for i,unit in [(yrs,'year'),(mo,'month')] if i)
        timelines[row['monthly_percentage']]=dict(elapsed=text,annual_pct=rounded(((1+r)**12-1)*100))
result=dict(sources={name:sha(HERE/name) for name in ['Reference.json','Wait.json','months.py']},
            paths=paths,timelines=timelines)
target=HERE/'Months.json'
payload=(json.dumps(result,sort_keys=True,separators=(',',':'))+'\n').encode()
if target.exists():
    assert target.read_bytes()==payload
else:
    target.write_bytes(payload)
print(sha(target),sum(map(int,paths)),timelines)
