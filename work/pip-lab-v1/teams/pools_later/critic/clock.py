"""Derived UTC clocks only. No access to market observations."""
from datetime import datetime, timedelta
from pathlib import Path
import json
import sys

assert sys.version_info[:2] == (3,12) and __debug__
assert sys.dont_write_bytecode and sys.flags.no_site and sys.flags.isolated
HERE=Path(__file__).resolve().parent
DAY=datetime.fromisoformat('2026-10-15T00:00:00+00:00')


def at(s):
    if s=='24:00:00':
        return 86400
    return int((datetime.fromisoformat('2026-10-15T'+s+'+00:00')-DAY).total_seconds())


def show(s):
    if s==86400:
        return '24:00:00'
    return (DAY+timedelta(seconds=s)).strftime('%H:%M:%S')


def bounds(start):
    # Enumerate each allowed second directly, including the otherwise unselected
    # five seconds that can still supply an intervening predecessor.
    voting = [set(range(start+m*60,start+m*60+60)) for m in range(5)]
    first = start+5*60+5
    windows = [set(range(first+k*60,first+k*60+60)) for k in range(16)]
    marks = [min(w)-min(w)%60 - 60 for w in windows]
    entire = set(range(start,max(windows[-1])+1))
    return voting,windows,marks,entire


def challenge(earlier,later,source_end):
    old,new,end=map(at,[earlier,later,source_end])
    assert new-old == 23*60 and end-old == 45*60
    _,_,old_marks,old_span=bounds(old)
    votes,windows,marks,span=bounds(new)
    assert not (old_span & span) and not (set(old_marks)&set(marks))
    assert min(span)-max(old_span)-1 == 115
    assert end-max(span)-1 == 55
    assert all(old<=s<end for s in old_span|span)
    ranks=set.union(*votes)
    usable=set.union(*windows)
    assert len(ranks)==300 and len(usable)==960
    assert span-(ranks|usable)==set(range(new+300,new+305))
    assert len(marks)==len(set(marks))==16 and all(m%60==0 for m in marks)
    assert all(set(range(m,m+60)).issubset(span) for m in marks)
    for j,w in enumerate(windows):
        assert min(w)-marks[j]==65 and max(w)-marks[j]==124
        assert all(5<=t-(marks[j]+60)<=64 for t in w)
    # The prior SOL minute stays fixed for the last five seconds in each window,
    # even after another wall-clock minute has completed.
    switches=sum(t//60 != min(w)//60 for w in windows for t in w)
    assert switches==16*5
    for t in range(old,end+1):
        index=(t-new-305)//60
        found=[j for j,w in enumerate(windows) if t in w]
        assert found==([index] if 0<=index<16 else [])
        assert (t in ranks)==(new<=t<new+300)
    assert min(usable)>max(ranks)
    # An eligible target must have at least one canonical observation in
    # selection minute five. Earlier archive data is never necessary to find it.
    assert min(votes[-1])>=new and max(votes[-1])<min(usable)
    assert max(windows[0])-min(votes[-1])==124
    assert max(usable)-min(votes[-1])==1024
    # Every admissible signal in window j binds to a sale in window j+2.
    assert all(min(windows[j+2])-max(windows[j])==61 and
               max(windows[j+2])-min(windows[j])==179 for j in range(1,14))
    return dict(earlier_end_exclusive=show(max(old_span)+1), gap_seconds=115,
                selection_start=show(min(ranks)),selection_end_exclusive=show(max(ranks)+1),
                buy_start=show(min(windows[0])),buy_end_exclusive=show(max(windows[0])+1),
                final_start=show(min(windows[-1])),final_end_exclusive=show(max(windows[-1])+1),
                projection_end_exclusive=show(end),spare_seconds=55,
                first_sol_minute=show(marks[0]),last_sol_minute=show(marks[-1]),
                sol_minutes=len(marks),switched_wall_clock_seconds=switches,
                checked_seconds_including_end=end-old+1,
                overlap_seconds=len(old_span & span),overlap_sol_minutes=len(set(old_marks)&set(marks)))


def put(name,out):
    data=(json.dumps(out,indent=2,sort_keys=True)+'\n').encode()
    path=HERE/name
    if path.exists():
        assert path.read_bytes()==data
    else:
        with path.open('xb') as f:
            f.write(data)


if __name__=='__main__':
    pairs={'opening':('00:05:00','00:28:00','00:50:00'),
           'late':('23:15:00','23:38:00','24:00:00')}
    put('Clocks.json',{k:challenge(*v) for k,v in pairs.items()})
    print('Both clock schedules are disjoint and contained in the original day.')
