"""Pure paper arithmetic. No quotes or account state are read or authenticated."""
from fractions import Fraction as F
from math import ceil, floor
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
setup = run_path(str(HERE/'separation/setup.py'))['setup']
limits = run_path(str(HERE/'range_room/limits.py'))['evaluate']
minimum = run_path(str(HERE/'efficiency/return_floor.py'))['evaluate']
deposits = run_path(str(HERE/'breadth/cash.py'))
offered = run_path(str(HERE/'churn/offered.py'))['evaluate']
without_fees = run_path(str(HERE/'reversal/disproof.py'))['evaluate']


def calculate(principal, size, bridge, entry, exit, sol, usdc, rents, *,
              extra=None, back=None, returned=0):
    """Return arithmetic conditions only. Unknown setup stops the calculation.

    principal and back are whole micro-USDC. sol and usdc are exact Fractions
    in USD per unit. entry, exit, rents and returned are integer lamports.
    'present' requires proven reuse. No second setup on exit is modeled.
    extra=0 explicitly assumes no other charges. returned includes only new
    setup actually recovered by the chosen cutoff. It never changes admission.
    """
    if (type(principal) is not int or principal<=0 or type(extra) is not int or extra!=0
            or any(type(n) is not int or not 0<=n<=50_000 for n in (entry,exit))
            or (back is not None and (type(back) is not int or back<0))):
        raise ValueError('Unknown or unsupported units, fee or extra debit')
    if (type(sol) is not F or type(usdc) is not F or not F(1,100)<=sol<=100_000
            or not F(995,1000)<=usdc<=F(1005,1000)):
        raise ValueError('Exact, in-range dollar rates required')
    state = setup(size,bridge,rents)
    if rents[170]<rents[165] or principal*min(1,usdc)<420_000:
        raise ValueError('Inconsistent setup or principal below the research floor')
    c = dict(principal=principal, size=size, bridge=bridge, entry=entry, exit=exit,
             sol=sol, usdc=usdc, cap=620_000, floor=420_000, **state)
    paid = principal*max(1,usdc)+(entry+state['rent'])*sol/1000
    best = F(97,100)*principal*min(1,usdc)-exit*sol/1000
    row = dict(principal=principal,size=size,bridge=bridge,entry=entry,exit=exit,**state,
               paid_up_microdollars=ceil(paid), cash_left_microdollars=floor(c['cap']-paid),
               best_margin_floor_microdollars=floor(best-F(85,100)*paid),
               recover_now=deposits['recover'](c,returned), returned=returned)
    row.update(limits(c))
    row.update(minimum(c))
    row.update(deposits['evaluate'](c))
    row.update(without_fees(c))
    row.update(dict(passes=None,extra_entry=None,extra_exit=None,extra_deposit=None)
               if back is None else offered(c,back))
    assert row['possible']==(row['joint_room']>=0)==(row['required'] is not None)
    if back is not None:
        assert row['passes']==(row['possible'] and back>=row['required'])
    return dict(**row, back=back, hypothetical=True, live_authority=False)
