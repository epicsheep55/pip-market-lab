"""Synthetic examples of how mark selection and missing receipts can change a conclusion.
No actual observations, collector code, account information or user configuration.
"""
from dataclasses import dataclass, replace
from fractions import Fraction as F
from itertools import permutations
import json


@dataclass(frozen=True)
class Reference:
    event: int
    received: int
    value: int
    sequence: int
    market: tuple = ("pool-A","lifecycle-1","base-A","unit-Q",6,6)
    covered: bool = True


def decide(records, expected, cutoff, later=False, origin_sequence=1):
    # Illustrative policy. First valid receipt for later prices. Conflicting
    # revisions of a selected event before the observer cutoff stay unknown.
    upper=cutoff+1200 if later else cutoff
    lower=cutoff+900 if later else cutoff-90
    valid=[r for r in records if r.market==expected and r.covered is True
           and type(r.value) is int and r.value>0
           and type(r.event) is int and type(r.received) is int and type(r.sequence) is int
           and lower<=r.event<=r.received and r.received-r.event<=90
           and (r.received<=upper if not later else
                (r.received<upper and r.sequence>origin_sequence))]
    if not valid:
        return None
    candidates=sorted(valid,key=(lambda r:(r.received,r.event,r.sequence)) if later
                      else (lambda r:(-r.event,r.received,r.sequence)))
    first=candidates[0]
    frontier=first.received if later else cutoff
    same=[v for v in candidates if v.event==first.event and v.received<=frontier]
    if any(v.value!=first.value for v in same):
        return None
    return first


def run():
    t=1000
    a=Reference(995,999,100,1)
    late=Reference(998,1001,200,2)
    new=Reference(1907,1911,101,3)
    delayed=Reference(1902,1950,99,4)
    conflicting=replace(new,received=1911,value=102,sequence=7)
    fresh=replace(new,value=103,received=2201)
    noisy=replace(new,market=("pool-B",)+new.market[1:],received=1907,value=130)
    changed=replace(new,market=(new.market[0],"lifecycle-2")+new.market[2:],received=1907,value=130)
    decide_entry=lambda rows: decide(rows,a.market,t)
    decide_end=lambda rows: decide(rows,a.market,t,True)
    tests=0
    rows=[a,late,noisy,changed,new,delayed]
    for order in permutations(rows):
        assert decide_entry(order)==a
        assert decide_end(order)==new
        tests+=1
    assert decide_end([a,late,noisy,changed]) is None
    assert decide_end([new,new])==new
    assert decide_end([new,conflicting]) is None
    assert decide_end([new,fresh])==new
    assert decide_end([delayed,new])==new
    assert min((delayed,new),key=lambda x:x.event)==delayed
    assert decide_end([replace(new,event=1899)]) is None
    assert decide_end([replace(new,event=1900)]) is not None
    assert decide_end([replace(new,event=2199,received=2199)]) is not None
    assert decide_end([replace(new,event=2200,received=2200)]) is None
    assert decide_end([replace(new,event=2199,received=2200)]) is None
    assert decide_end([replace(new,event=1907,received=1997)]) is not None
    assert decide_end([replace(new,event=1907,received=1998)]) is None
    assert decide_end([replace(new,sequence=1)]) is None
    assert decide_end([new,replace(conflicting,received=1912)])==new
    assert decide_end([new,conflicting,delayed]) is None
    assert decide_end([replace(new,event=2200,received=2201)]) is None
    assert decide_entry([late]) is None
    assert decide_entry([a,late])==a
    for k in range(1,1201):
        unseen=replace(a,received=t+k,value=100+k)
        assert decide_entry([a,unseen]+rows)==a
        assert decide_end([new,replace(unseen,event=1907,sequence=3,received=2200+k)])==new
    # Exactly the same eligible later observations have opposite signs
    # when selected by event time instead of first-known time.
    by_event=F(delayed.value,a.value)-1
    by_receipt=F(new.value,a.value)-1
    assert by_event == -by_receipt == -F(1,100)
    # Removing a later observation must preserve each predeclared origin.
    tape=[[a,new],[a,delayed],[a,noisy],[a,late]]
    accepted=lambda groups:[decide_end(g) is not None for g in groups]
    with_two=accepted(tape)
    tape[1].remove(delayed)
    with_one=accepted(tape)
    assert len(with_two)==len(with_one)==4 and sum(with_two)==2 and sum(with_one)==1
    # Repeating starts within 30 minutes do not extend the previous kept
    # start's exclusion. The comparison clock is separate for each group.
    kept=[]
    last={}
    for origin,grp in [(0,"a"),(899,"a"),(900,"b"),(1799,"a"),(1800,"a"),(2699,"b"),(2700,"b")]:
        if grp not in last or origin-last[grp]>=1800:
            kept.append((origin,grp))
            last[grp]=origin
    assert kept==[(0,"a"),(900,"b"),(1800,"a"),(2700,"b")]
    assert [v for v in kept if 3000-v[0]>=1200]==kept[:3]
    return dict(input_permutations=tests,after_cutoff_mutations=2400,
                events_seen_first_percent=100*float(by_receipt),
                earliest_source_event_percent=100*float(by_event),
                fixed_support=len(with_two),covered_initially=sum(with_two),
                covered_after_delete=sum(with_one))


if __name__=="__main__":
    print(json.dumps(run(),sort_keys=True))
