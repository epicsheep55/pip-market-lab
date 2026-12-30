"""Synthetic edge cases and descriptive decomposition of the original comparison."""
import csv
import json
import math
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import study as s

def synthetic():
    names = []
    def tr(label, ok):
        s.require(ok, label)
        names.append(label)
    def reject(label, func):
        try:
            func()
        except ValueError:
            names.append(label)
        else:
            raise AssertionError(label)
    tr('199 unavailable and one exact tie', s.scores([1.]*200) == [None]*199 + [0])
    tr('one representable step above a tie', s.scores([1.]*199+[math.nextafter(1.,2.)])[-1] == 1)
    tr('one representable step below a tie', s.scores([1.]*199+[math.nextafter(1.,0.)])[-1] == 0)
    tr('oldest close evicted', s.scores([1.] + [2.]*200)[-2:] == [1,0])
    sample = [1.]*180 + [3.,1.,2.,6.]*10
    tr('future perturbation leaves signals unchanged', s.scores(sample) == s.scores(sample+[1e9])[:-1])
    d = ['2020-01-%02d' % j for j in (2,3,6,7,8,9,10,13)]
    p = [1.]*len(d)
    def trial(flags, prices=p):
        return s.run(d, prices, flags, 1, 7, 'breadth','standard')
    ac, mo, trd = trial([3,2,3,3,3,3,3,2])
    tr('prior close and inclusive threshold', trd[0]['entered']==d[1] and trd[0]['sold']==d[2])
    tr('three-session wait', ac['blocked']==2 and trd[1]['entered']==d[5])
    tr('final liquidation closes all positions', trd[-1]['sold']==d[7] and ac['closures']==2)
    tr('unchanged price loses precisely both sets of expenses',
       abs(ac['net']+ac['fees'])<1e-8 and ac['net']<0)
    tr('exit reserve applied once', abs(mo[0]['closing']-trd[-1]['cash'])<1e-8)
    tr('blocked desire expires', trial([3,2,3,3,2,2,3,4])[0]['buys']==1)
    tr('no buy on terminal day', trial([2]*6+[4,4])[0]['cash']==s.START)
    tr('no same-close response', trial([2,4,2,2,2,2,2,2])[2][0]['entered']==d[2])
    reject('unpriced final exit withheld', lambda:trial([4]*8,[1.]*7+[float('nan')]))
    reject('missing signal withheld', lambda:trial([None]+[4]*7))
    pair = [(datetime(2026,5,22),2.),(datetime(2026,5,25),None),(datetime(2026,5,26),3.)]
    def panel(x):
        return s.panel(x,[{'SPY':'2.'},{'SPY':'3.'}],['2026-05-22','2026-05-26'],['Date','SPY'])
    tr('blank holiday excluded', panel(pair)[2]==['2026-05-25'])
    reject('extra populated date rejected', lambda:panel([pair[0],(pair[1][0],1.),pair[2]]))
    reject('duplicate date rejected', lambda:panel(pair+pair[-1:]))
    reject('missing session rejected', lambda:panel(pair[:-1]))
    reject('misordered field rejected', lambda:panel(pair[::-1]))
    reject('invalid index rejected', lambda:s.panel([(pair[0][0],-1.)],[{}],['2026-05-22'],['Date','^GSPC']))
    reject('one-step adjusted price change rejected',
           lambda:panel([(pair[0][0],math.nextafter(2.,3.)),*pair[1:]]))
    return names

def original():
    dates, values, empty = s.inputs()
    flags = s.daily(dates,values)
    final = json.loads((ROOT/'Summary.json').read_bytes())
    for k in (0,1,21,198,199,200,531,1269,2484,2889,2901):
        prefix = dates[:k+1]
        past = {x:v[:k+1] for x,v in values.items()}
        current = s.observe(dates,values,flags,empty,dates[k])
        expected = s.observe(prefix,past,s.daily(prefix,past),empty,dates[k])
        s.require(expected==current,'prefix disagreement')
    s.require(final['indexes']==expected['indexes'],'latest display')
    with (ROOT/'Trades.csv').open('r',encoding='ascii',newline='') as f:
        trades = [r for r in csv.DictReader(f) if r['strategy']=='breadth' and r['cost']=='standard']
    inside = set()
    for leg in trades:
        inside.update(range(dates.index(leg['entered']),dates.index(leg['sold'])))
    periods = range(dates.index(s.LO), dates.index(s.HI))
    outside = sorted(set(periods) - inside)
    prices = values['SPY']
    def multiple(which):
        return math.prod(prices[k+1]/prices[k] for k in which)
    active, missed, passive = multiple(sorted(inside)), multiple(outside), multiple(periods)
    s.require(abs(active*missed-passive)<1e-11 and len(inside)==1988 and len(outside)==648,
              'gross decomposition')
    # This describes the fixed schedule after scoring. It introduces no new signal.
    controls = final['test']['standard']
    gross_gap = s.START*(passive-active)
    total_gap = controls['spy']['cash'] - controls['breadth']['cash']
    extra_drag = total_gap - gross_gap
    return dict(held_intervals=len(inside), cash_intervals=len(outside), intervals_total=len(periods),
        cash_intervals_spy_gain_pct=s.pct(missed-1), gross_gap_usd=round(gross_gap,2),
        cost_drag_difference_usd_including_compounding=round(extra_drag,2),
        gross_comparison_only=True, asof_prefix_checks=11)

if __name__ == '__main__':
    s.require(s.digest(ROOT/'Receipt.json')=='4d2b5a79cad27da3ab5266b11fb0ce29e2537d72b592505afa1ffc9c1efd40af',
              'receipt changed')
    rec = json.loads((ROOT/'Receipt.json').read_bytes())
    for filename, sha in {**rec['outputs'],'study.py':rec['script']}.items():
        s.require(s.digest(ROOT/filename)==sha,'result changed')
    results = dict(synthetic=synthetic(), retrospective=original(), checks_sha256=s.digest(Path(__file__)))
    print('Checks',s.output('Checks.json',results))
