"""One budget. Percentages are hurdles, not projected investment results."""
from decimal import Decimal as D, localcontext
from itertools import product
from pathlib import Path
from hashlib import sha256
import sys,json
HERE=Path(__file__).resolve().parent
def sha(p):return sha256(p.read_bytes()).hexdigest()
def pct(q):return str((100*q).quantize(D('.000001')))
def money(q):return str(q.quantize(D('.01')))
def scenario(opening,reserve,private,monthly=4000):
    if type(opening)is not int or type(monthly)is not int or min(opening,monthly)<=0:raise ValueError('positive cash required')
    if not all(type(k)is int and 0<=k<=100 for k in (reserve,private))or reserve+private>=100:
        raise ValueError('no independent liquid sleeve')
    capital=D(opening)
    protected=capital*reserve/100
    locked=capital*private/100
    at_work=capital-protected-locked
    target=12*D(monthly)
    cash_hurdle=(target+locked)/at_work
    total_hurdle=target/at_work
    assert protected+locked+at_work==capital
    assert abs(at_work*(1+cash_hurdle)+protected-capital-target)<D('1e-18')
    assert abs(at_work*(1+total_hurdle)+locked+protected-capital-target)<D('1e-18')
    return dict(capital=opening,reserve_pct=reserve,private_pct=private,protected=money(protected),illiquid=money(locked),liquid_strategy=money(at_work),gain_target=money(target),need_at_cost_pct=pct(total_hurdle),need_if_lost_pct=pct(cash_hurdle),need_for_liquid_end_pct=pct(cash_hurdle),accessible_if_at_cost_target_met=money(capital+target-locked))
def growing(balance):
    m=D(4000)/balance
    goal=12*m
    c=1+m
    v=D(balance)
    for _ in range(12):v=v*c-4000
    assert abs(v-balance)<D('1e-18')
    return dict(capital=balance,gain_hurdle_pct=pct(goal),monthly_with_draws_pct=pct(m),effective_annual_with_draws_pct=pct(c**12-1),months=12,distributions=48000)
def table():
    with localcontext()as ctx:
        ctx.prec=60
        groups=[scenario(40000,r,p)for r,p in product((0,10,20,50),(0,5,10,20))]
        assets=[growing(c)for c in (40000,80000,160000,400000,800000)]
        return dict(experiment='PIP-267',plan=sha(HERE/'Plan.md'),logic=sha(HERE/'budget.py'),assumptions=True,executable=False,allocations=groups,growing=assets)
if __name__=='__main__':
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)and __debug__
    for x in [(-1,0,0),(40000,100,0),(40000,65,40),(40000,5,-1),(40000,5.0,40),(40000,0,0,0),(40000,False,20)]:
        try:scenario(*x)
        except ValueError:pass
        else:raise ValueError('overlap')
    doc=table()
    target=HERE/'Hurdles.json'
    b=(json.dumps(doc,allow_nan=False,indent=1,sort_keys=True)+'\n').encode('ascii')
    if not target.exists():
        with target.open('xb')as w:w.write(b)
    assert target.read_bytes()==b
    print(sha(target),len(doc['allocations']),len(doc['growing']))
    print(doc['allocations'][6])
