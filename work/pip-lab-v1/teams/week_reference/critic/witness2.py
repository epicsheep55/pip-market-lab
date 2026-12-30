"""PIP-185 synthetic arithmetic and chronology checks. No market or engine imports."""
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
from math import comb, floor
from pathlib import Path
import json
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
DESIGN={'teams/week_reference/Plan.md':'95e1c3ac877895ea9cc364866cb45fe7f4c54aea73354d24bbeb42a5c41cc399',
        'teams/week_reference/critic/witness.py':'2efc185307b5436947494d418c0747265c3bfc37a72bb7108d327e42f774c7b6',
        'teams/agent_crypto/Test.md':'d361ab5ad170ecc5f18b35d5513c713199d5c387c5fabdd2f4d075d51e8e5667',
        'Study.md':'f6053004baa8c6c1a861e03f9a6675b68eb0cef5ab1e94c77405751d6582e176',
        'engine/sim.py':'af0d9e1b74ff1176ac8db60feec80e2b5360134c3eb1351d44a373883af1b450',
        'engine/rules.py':'6d8314d1b7bcbfb34fd4658a5fca42102b1a0c07b72c6f2263bf27db5183622e'}


def gate(history,decision_hour):
    # Synthetic timestamps in hours since UTC midnight on the first dummy day.
    day=decision_hour-decision_hour%24
    prior=[history.get(h) for h in range(day-168,day)]
    if any(v is None or min(v)<=0 for v in prior):
        return None
    return prior[-1][1]>prior[0][0]


def daily():
    bar={h:(100,100) for h in range(240)}
    bar[0]=(100,120)
    bar[167]=(100,101)
    bar[168]=(100,90)
    bar[191]=(100,99)
    assert [gate(bar,h) for h in (168,174,180,186)]==[True]*4
    assert gate(bar,192) is False and gate(bar,162) is None
    assert gate(dict(bar|{167:(100,100)}),168) is False
    assert gate(dict(bar|{167:(100,99)}),168) is False
    assert gate(dict(bar|{70:(0,0)}),168) is None
    assert gate(dict(bar|{70:None}),168) is None
    assert gate(dict(bar|{168:None}),186) is True
    assert gate(dict(bar|{168:None}),192) is None
    return {'four_decisions_one_anchor':True,'first_bar_open':True,'strict_rise':True,
            'interior_gap_unknown':True,'decision_day_hidden':True}


def finish(opens_lows,start,span):
    price=opens_lows.get(start)
    if not price or price[0]<=0:
        return 'no_entry',start,None
    entry=price[0]
    limit=.85*entry
    for h in range(start,start+span):
        if h not in opens_lows or opens_lows[h][0]<=0:
            return 'unpriced',h,None
        op,low=opens_lows[h]
        if low<=limit:
            return 'stop',h,min(.85,op/entry)
    last=start+span
    if last not in opens_lows or opens_lows[last][0]<=0:
        return 'unpriced',last,None
    return 'time',last,opens_lows[last][0]/entry


def calendar():
    data={h:(100,95) for h in range(33)}
    data[0]=(10,1)
    data[13]=(120,1)
    assert finish(data,1,12)==('time',13,1.2)
    assert finish(data|{1:(100,85)},1,12)==('stop',1,.85)
    assert finish(data|{4:(67,60)},1,12)==('stop',4,.67)
    assert finish(data|{1:(0,0)},1,12)==('no_entry',1,None)
    assert finish(data|{12:(0,0)},1,12)==('unpriced',12,None)
    assert finish(data|{13:(0,0)},1,12)==('unpriced',13,None)
    assert finish(data|{4:(84,84),5:(0,0)},1,12)==('stop',4,.84)
    def scheduled(signals,done,end=32):
        busy=-1
        selected=[]
        for hour in signals:
            if hour<=busy or hour+13>=end:
                continue
            selected.append(hour)
            busy=done[hour]
        return selected
    assert scheduled([0,6,12,18],{0:6,6:19,12:25,18:31})==[0,12]
    assert scheduled([0,6,12,18],{0:13,6:19,12:25,18:31},31)==[0]
    # Start from 18:00 UTC. A blocked choice still consumes its original slot.
    candidates=[18,24,30,36]
    ends={t:t+13 for t in candidates}
    original=scheduled(candidates,ends,50)
    filtered=[d for d in original if d>=24]
    wrong=scheduled([d for d in candidates if d>=24],ends,50)
    assert original==[18,36] and filtered==[36] and wrong==[24]
    return {'original':original,'filtered':filtered,'rerun_incorrect':wrong,
            'decision_at_stop_blocked':True,'worse_gap_at_open':True,'sale_open_only':True,
            'no_entry_vs_unresolved':True}


def cost(amount,ratio,stress=False):
    rate,charge=(50,6200) if stress else (20,3100)
    return floor(amount*((10000-rate)/10000)**2*ratio)-amount-2*charge


def fits(cash,amount,stress=False):
    return 420000<=amount<=620000 and amount%10000==0 and (
        amount+(12400 if stress else 6200)<=min(820000,cash//10))


def budget():
    for stress in (False,True):
        for amount in (420000,620000):
            threshold=10*(amount+(12400 if stress else 6200))
            assert fits(threshold,amount,stress) and not fits(threshold-1,amount,stress)
    normal=cost(620000,.85)
    worse=cost(620000,.85,True)
    assert (normal,worse)==(-101306,-110657)
    before=8000000+16*normal
    stressed=8000000+16*worse
    assert fits(before,620000) and not fits(stressed,620000,True)
    assert fits(stressed,610000,True) and fits(stressed-worse,620000,True)
    before_skip=8000000+17*normal
    winner=cost(620000,2)
    filtered=before_skip+normal
    baseline=filtered+winner
    assert fits(before_skip,620000) and fits(baseline,620000) and not fits(filtered,620000)
    return dict(standard_stop=normal,stress_stop=worse,after_sixteen_standard=before,
                after_sixteen_stress=stressed,skipped_winner=winner,
                after_eighteen_standard=baseline,after_eighteen_filtered=filtered)


def precision():
    different=[]
    for order,sale,entry,stress in [(620000,50,31,False),(420000,25,14,False),(620000,32,31,True)]:
        rate,charge=(50,6200) if stress else (20,3100)
        raw=cost(order,sale/entry,stress)
        rounded=cost(order,round(sale/entry,12),stress)
        exact=floor(order*Fraction(10000-rate,10000)**2*Fraction(sale,entry))-order-2*charge
        assert len({raw,rounded,exact})==2 and max(raw,rounded,exact)-min(raw,rounded,exact)==1
        different.append(dict(principal=order,entry=entry,sale=sale,stress=stress,
                              full_engine=raw,rounded_ratio=rounded,exact_rational=exact))
    return different


def control(rows):
    groups=defaultdict(list)
    retained=Counter()
    for month,asset,stake,net,kept in rows:
        groups[month,asset,stake].append((net,kept))
        if kept:
            retained[asset]+=net
    expected=Fraction(0)
    mixed=0
    for trades in groups.values():
        n=len(trades)
        k=sum(kept for _,kept in trades)
        values=[amount for amount,_ in trades]
        brute=Fraction(sum(sum(x) for x in combinations(values,k)),comb(n,k))
        assert brute==Fraction(k*sum(values),n)
        expected+=brute
        mixed+=0<k<n
    net=sum(retained.values())
    chosen=[net for _,_,_,net,k in rows if k]
    return (net,expected,mixed,net-max(0,max(chosen)) if chosen else None,
            net-max([0,*retained.values()]))


def random_control():
    rows=[(1,'A',620000,1200,1),(1,'A',620000,-50,0),(1,'A',620000,901,0),
          (2,'A',620000,-400,1),(1,'B',620000,700,1),(1,'B',620000,-500,0),
          (1,'A',610000,999,0)]
    trial=control(rows)
    assert trial==(1500,Fraction(1151,3),2,300,700)
    no_mixed=control(rows[::3])
    assert no_mixed[2]==0 and no_mixed[0]==no_mixed[1]
    best=[(1,'A',620000,700,1),(2,'A',620000,700,1),(2,'B',620000,-200,1)]
    one_removed=1200-700
    assert control(best)[3:]==(500,-200) and one_removed==500
    assert control([(1,'A',620000,-5,1)])[3]==-5
    assert control([(1,'A',620000,10,1)])[3]==0
    assert control([(1,'A',620000,10,0)])[3] is None
    return dict(net=trial[0],expectation=str(trial[1]),mixed=trial[2],less_best_pair=trial[3],less_best_symbol=trial[4],
                no_mixed_ties=True,second_example_less_best_symbol=-200,second_example_less_best_pair=500)


def witnesses():
    return dict(anchor=daily(),timing=calendar(),affordability=budget(),
                rounding=precision(),random=random_control())


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site and
            sys.flags.isolated and sys.dont_write_bytecode):
        raise SystemExit('Use Python 3.12 -I -S -B')
    for relative,want in DESIGN.items():
        assert sha256((LAB/relative).read_bytes()).hexdigest()==want
    proof=dict(methods=DESIGN,program=sha256(Path(__file__).read_bytes()).hexdigest(),
               synthetic_only=True,results=witnesses())
    target=HERE/'Proof-2.json'
    payload=(json.dumps(proof,indent=2,sort_keys=True)+'\n').encode('ascii')
    if not target.exists():
        with target.open('xb') as stream:
            stream.write(payload)
    assert target.read_bytes()==payload
    print(sha256(payload).hexdigest())
