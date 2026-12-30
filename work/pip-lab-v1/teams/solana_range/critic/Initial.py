"""Independent PIP-96 arithmetic witnesses on in-memory synthetic bars only."""
from datetime import date
from fractions import Fraction as F
from hashlib import sha256
from math import floor
from pathlib import Path
import json
import sys

BASE=Path(__file__).resolve().parent
UNIT=10**11
S=10**6
P=F(62,100)
FEE=F(6129,100)*F(50000,10**9)
SETUP=F(6129,100)*F(754475,10**9)
NAMES=('JUP','PYTH','RAY')


def ticks(q):
    scaled=q*UNIT
    assert scaled.denominator==1
    return int(scaled)


def terms(bp,charge=True,free=False):
    assert type(bp) is int and 0<=bp<10000
    fee=F(0) if free else FEE
    debit=P+fee+(SETUP if charge else 0)
    flat=P*F(10000-bp,10000)**2
    def gross(ratio):
        return floor(flat*ratio*S)
    def stopped(raw):
        return F(raw,S)-fee<=debit*F(85,100)
    def profit(raw):
        return F(raw,S)-fee>debit
    # Search the transitions using the inequalities. This does not solve them symbolically.
    def first_true(predicate):
        lo,hi=0,S
        assert not predicate(lo) and predicate(hi)
        while hi-lo>1:
            m=(lo+hi)//2
            if predicate(m):
                hi=m
            else:
                lo=m
        return hi
    safe=first_true(lambda raw:not stopped(raw))
    profitable=first_true(profit)
    reverse=first_true(lambda raw:F(raw,S)-2*fee>=F(95,100)*P)
    boundary=F(safe,S)/flat
    assert gross(boundary)==safe
    assert not stopped(safe) and stopped(gross(boundary-F(1,10**12)))
    assert not profit(profitable-1) and profit(profitable)
    assert gross(1)>=reverse
    mark=min(F(97,100)*P,F(gross(1),S))-fee
    assert mark>F(85,100)*debit
    assert debit<=F(8,10) and debit<=F(8,10)-F(1,10**6)
    assert 10*ticks(debit)-1<10*ticks(debit)
    return dict(debit=ticks(debit),fee=ticks(fee),flat_raw=gross(1),
                flat_net=ticks(F(gross(1),S)-debit-fee),floor95_first_pass=reverse,
                last_stop_raw=safe-1,first_safe_raw=safe,first_positive_raw=profitable,
                safe_ratio=[boundary.numerator,boundary.denominator],
                stress_gap_to_80pct=ticks(F(gross(F(4,5)),S)-debit-fee))


def cash():
    def affordable(balance,expense):
        return expense<=min(F(4,5),balance/10,balance)
    first=P+FEE+SETUP
    repeat=P+FEE
    for expense in (first,repeat):
        assert affordable(10*expense,expense)
        assert not affordable(10*expense-F(1,UNIT),expense)
    free=F(8)
    net_sale=F(613815,S)-FEE
    i=0
    stops={}
    while affordable(free,repeat if i else first):
        free-=repeat if i else first
        free+=net_sale
        i+=1
        if i in (1,2,100,102,103,139,140):
            stops[str(i)]=ticks(free)
    assert i==140 and free==F(622979822725,UNIT)
    assert stops['100']==672235822725
    assert affordable(F(stops['102'],UNIT),first)
    assert not affordable(F(stops['103'],UNIT),first)
    assert affordable(F(stops['103'],UNIT),repeat)
    continuous=ticks(2*net_sale-first-repeat)
    resets=ticks(2*(net_sale-first))
    assert continuous-resets==ticks(SETUP)
    return dict(available_tenths_checks=4,remaining=stops,blocked_same_name=141,
                after_103_new_name_blocked=True,after_103_same_name_fits=True,
                continuous_two_flat_net=continuous,two_separate_flat_net=resets)


def membership():
    # Hours relative to the six-hour decision boundary D=0.
    def rule(history):
        if any(i not in history for i in range(-25,0)):
            return 'missing'
        highs,lows,closes=zip(*(history[k] for k in range(-25,-1)))
        _,breach,finish=history[-1]
        if finish>max(highs):
            return 'continuation'
        if breach<min(lows)<finish:
            return 'recovery'
        return 'none'
    warm={i:(110,90,100) for i in range(-25,-1)}
    cases=[((100,89,91),'recovery'),((110,89,110),'recovery'),((110,90,91),'none'),
           ((100,89,90),'none'),((99,85,86),'none'),((111,89,111),'continuation'),
           ((111,90,110),'none'),((111,90,111),'continuation')]
    for trigger,expected in cases:
        tape={**warm,-1:trigger}
        assert rule(tape)==expected
        assert rule({**tape,0:(200,10,190),1:(200,10,10)})==expected
        assert rule({**tape,-26:(200,10,10)})==expected
        del tape[-12]
        assert rule(tape)=='missing'
    def opening(signals,available,occupied=False):
        for name in NAMES:
            if not occupied and name in signals:
                return name if name in available else None
        return None
    assert opening(set(NAMES),set(NAMES))=='JUP'
    assert opening(set(NAMES),{'PYTH','RAY'}) is None
    assert opening(set(NAMES)-{'JUP'},set(NAMES))=='PYTH'
    assert opening(set(NAMES),set(NAMES),True) is None
    return dict(trigger_edges=len(cases),context_mutations=len(cases)*3,order_checks=4)


def adverse():
    # Synthetic entry price 100. Each bar is (open,low). The next open alone can
    # settle a stop signaled at completion of the previous held hour.
    def resolve(bars):
        debit=P+FEE+SETUP
        def quote(mark):
            return floor(P*F(995,1000)**2*F(mark,100)*S)
        for h in range(48):
            if h not in bars:
                return 'unknown',None,None
            low=bars[h][1]
            stop=F(quote(low),S)-FEE<=F(85,100)*debit
            if stop or h==47:
                if h+1 not in bars:
                    return 'unknown',None,None
                opening=bars[h+1][0]
                price=min(low,opening) if stop else opening
                return ('stop' if stop else 'age'),h+1,ticks(F(quote(price),S)-debit-FEE)
        raise AssertionError('horizon')
    quiet={j:(100,100) for j in range(49)}
    assert resolve(quiet)==('age',48,-5855577275)
    assert resolve({0:(100,90),1:(80,75)})==('stop',1,-18131877275)
    assert resolve({0:(100,90),1:(105,40)})==('stop',1,-11993677275)
    assert resolve({0:(100,90),2:(100,100)})==('unknown',None,None)
    assert resolve({j:b for j,b in quiet.items() if j!=24})==('unknown',None,None)
    assert resolve({j:b for j,b in quiet.items() if j!=48})==('unknown',None,None)
    assert resolve({**quiet,47:(100,90),48:(105,45)})==('stop',48,-11993677275)
    return dict(cases=7,age_only_net=resolve(quiet)[-1],
        stop_then_gap_net=resolve({0:(100,90),1:(80,75)})[-1],
        stop_then_bounce_net=resolve({0:(100,90),1:(105,40)})[-1])


def clocks():
    a,b,c=[date.fromisoformat(s) for s in ('2024-04-01','2025-08-01','2026-12-01')]
    values=[]
    for start,end in ((a,b),(b,c),(a,c)):
        hours=(end-start).days*24
        stamps=range(0,hours,6)
        admitted=[d for d in stamps if d+1+48<hours]
        assert admitted[-1]+49<hours<=admitted[-1]+6+49
        values.append(dict(hours=hours,decisions=len(stamps),admissible=len(admitted)))
    assert [v['admissible'] for v in values]==[1940,1940,3888]
    assert [v['decisions'] for v in values]==[1948,1948,3896]
    return values


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode):
        raise SystemExit('Use Python 3.12 -I -B -S')
    cases=dict(free=terms(0,False,True),existing=terms(50,False),
               standard=terms(50),stress150=terms(150),stress150_repeat=terms(150,False))
    proof=dict(arithmetic=cases,stops=adverse(),cash=cash(),calendar=clocks(),signals=membership(),
               source=sha256(Path(__file__).read_bytes()).hexdigest(),synthetic_only=True,
               monetary_units='1e-11 USD unless raw microdollars or a ratio')
    payload=(json.dumps(proof,sort_keys=True,indent=2)+'\n').encode('ascii')
    dest=BASE/'Synthetic.json'
    if not dest.exists():
        with dest.open('xb') as out:
            out.write(payload)
    assert dest.read_bytes()==payload
    print(sha256(payload).hexdigest())
