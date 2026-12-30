"""Synthetic controls only. No historical data reads or outputs."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from frozen import m, SHIFT
from replay_later import ensure_schedule, shift, opening_budget, dated_cash
from collections import Counter
import tests as original_tests


def check():
    original_tests.check()
    timing = ensure_schedule()
    assert timing['break_seconds']==115 and timing['unused_seconds']==55
    artificial = ((t,None,None,dict(tag='sample')) for t in [0,SHIFT-1,SHIFT,SHIFT+304,SHIFT+305,SHIFT+1264,SHIFT+1265])
    counts = Counter()
    assert [v[0] for v in shift(artificial,counts)]==[0,304,305,1264,1265]
    assert counts=={'sample':7}
    data = {i:[original_tests.synthetic(620_000)]*16 for i in (1,2,3)}
    flags = {1:True,2:True,3:True}
    ordering = {1:5,2:6,3:7}
    prices = [100*10**6]*16
    rejected = opening_budget(data,flags,ordering,prices[0],75,'october')
    assert all(q['bridge']>0 and 'basis' not in q for q in rejected.values())
    assert all(q['terminal']==m.BALANCE for q in dated_cash(rejected,data,prices,75))
    data[1][0]='event_exception'
    lower = [30*10**6]*16
    permitted = opening_budget(data,flags,ordering,lower[0],75,'october')
    assert 'basis' not in permitted[1] and permitted[2]['bridge']>0 and permitted[3]['bridge']==0
    data[2][3]='absent'
    recovery = dated_cash(permitted,data,lower,75)
    assert all((q['terminal'] is None)==(q['coverage']=='strict') for q in recovery)
    data[2][1]=original_tests.synthetic(100_000)
    assert all(q['terminal'] is None for q in dated_cash(permitted,data,lower,75))
    print('Timing, gap and date checks passed')


if __name__=='__main__':
    check()
