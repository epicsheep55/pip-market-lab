"""Reconcile two independent matched-control runs with exact units and counts."""
import sys,json,math
from fractions import Fraction
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from replay import HERE,pinned,once,CASH,PLAN,digest
R='fc691c7f0e43a97edb583d91e783a13f5d5cec63c0adacd91100db4779ea64e3'
OTHER='3d92bc3b27fbfd39f2524d53250580f9e82b773e9d04f74d9bcb91a6565b433f'
def agree(a,b):
    if a!=b:raise ValueError((a,b))
def verify():
    pinned(HERE/'Plan.md',PLAN)
    op=json.loads(pinned(HERE/'Results.json',R))
    pinned(HERE/'Values.json',op['inputs'])
    pinned(HERE/'replay.py',op['code'])
    test=json.loads(pinned(HERE.parent/'teams/fair_draw_critic/Receipt.json',OTHER))
    agree(op['both'],test['both_pass'])
    agree(test['calendars_reconciled'],[456,456])
    for a,b in zip(op['cases'],test['windows'],strict=True):
        agree(a['seed'],b['seed'])
        agree(a['passed'],b['passes'])
        for c,x in a['tests'].items():
            y=b[c]
            agree(x['pick'],y['selection'])
            agree(Fraction(x['mean_x6'],6),Fraction(y['exact_uniform_mean']))
            agree(Fraction(x['variance_x36'],36),Fraction(y['uniform_variance']))
            for end in ('minimum','maximum'):
                agree(x[end]+CASH,y['capacity']['terminal_'+('lower' if end=='minimum' else 'upper')+'_bound'])
            z=x['simulated']
            for lk,rk in [('ahead','strictly_above_model'),('tied','equal_model'),('beaten','strictly_below_model'),
                  ('n','count'),('positive','strictly_above_cash'),('mean','mean'),('q05','p05'),('q50','p50'),('q95','p95')]:
                agree(z[lk],y['uniform'][rk])
            agree(z['n']-z['positive']-z['below_cash'],y['uniform']['equal_cash'])
            for lk,rk in [('rotation_average','mean'),('rotations_better','strictly_above_model'),('rotations_tied','equal_model'),
                  ('rotations_positive','strictly_above_cash')]:
                agree(x[lk],y['rotations'][rk])
            agree(min(x['rotation_values']),y['rotations']['minimum'])
            agree(max(x['rotation_values']),y['rotations']['maximum'])
    return dict(operator=R,independent=OTHER,design=PLAN,verified=True,method=digest(Path(__file__).read_bytes()),
         distinct_dates=sum(q['days'] for q in test['windows']),input_checks=op['inputs'],total_independent_market_periods_claimed=None)
if __name__=='__main__':print(once('Match.json', verify()))