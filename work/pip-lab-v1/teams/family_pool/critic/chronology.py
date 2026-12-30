"""Invented event clocks. Only execution rules common to the original fixed calendar."""
from fractions import Fraction
from math import floor


def delta(stake,ratio,high=False):
    bp,fee=(50,6200) if high else (20,3100)
    return floor(stake*((10000-bp)/10000)**2*ratio)-stake-2*fee


def outcome(bars,clock,hours):
    # Synthetic bars contain (open,low). The decision may access only earlier observations.
    enter=clock+1
    sale=enter+hours
    if not bars.get(enter,(0,0))[0]:
        return 'no_entry',enter,None
    amount=bars[enter][0]
    for t in range(enter,sale):
        if t not in bars or bars[t][0]<=0:
            return 'unpriced',t,None
        if bars[t][1]<=.85*amount:
            return 'stop',t,min(.85,bars[t][0]/amount)
    if sale not in bars or bars[sale][0]<=0:
        return 'unpriced',sale,None
    return 'time',sale,bars[sale][0]/amount


def original_size(balance,high=False):
    fixed=12400 if high else 6200
    feasible=[p for p in range(420000,620001,10000) if p+fixed<=820000 and
              Fraction(balance,10)>=p+fixed]
    return max(feasible,default=0)


def tests():
    tape={t:(100,99) for t in range(26)}
    assert outcome(tape|{0:(1,1),13:(150,1)},0,12)==('time',13,1.5)
    assert outcome(tape|{1:(100,85)},0,12)==('stop',1,.85)
    assert outcome(tape|{1:(0,0)},0,12)==('no_entry',1,None)
    assert outcome(tape|{2:(0,0)},0,12)==('unpriced',2,None)
    assert outcome(tape|{13:(0,0)},0,12)==('unpriced',13,None)
    assert outcome(tape|{12:(64,53),13:(0,0)},0,12)==('stop',12,.64)
    assert outcome(tape|{12:(100,85)},6,12)==('stop',12,.85)
    assert outcome(tape|{13:(100,85)},6,12)==('stop',13,.85)
    results={}
    for high,fee,name in ((False,3100,'standard'),(True,6200,'stress')):
        for ticket in (420000,620000):
            needed=10*(ticket+2*fee)
            assert original_size(needed,high)==ticket
            assert original_size(needed-1,high)==(610000 if ticket==620000 else 0)
        gain=delta(620000,1.5,high)
        stop=delta(620000,.85,high)
        assert gain+stop==(177666 if high else 198777)
        # New stakes must not include a price from a later clock.
        before=10*(620000+2*fee)-1
        assert original_size(before,high)==610000 and original_size(before+gain,high)==620000
        results[name]=dict(two_fees=2*fee,largest_debit=620000+2*fee,
                           gain=gain,stop=stop,simultaneous_settlement=gain+stop,
                           just_short_balance=before,just_short_order=original_size(before,high))
    return dict(controls=results,missing_entry_is_no_fill=True,missing_prices_halt=True,
                entry_stop_inclusive=True,scheduled_exit_low_excluded=True,worse_open_respected=True)
