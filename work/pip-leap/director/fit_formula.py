"""Offline exact check of Fit's two mathematical inequalities.
Does not assess account access, actual fees, liquidity or any live operation.
"""
from fractions import Fraction as F
from math import floor

MARKS = (F(40),F(60),F("61.29"),F(80),F(100),F(150),F(200))
CAP=820000
MINIMUM=420000
ENTRY=50000
EXIT=50000
RESERVE=5000000
TARGETS=(420000,620000,820000)
ASSUMED=(0,767350,1521825)


def value(q,lamports):
    return F(q)*lamports/1000


def max_amount(q,deposit,charge):
    return floor(CAP-value(q,deposit+charge))


def margin(q,p,d,e):
    return F(97*p,100)-value(q,EXIT)-F(85,100)*(p+value(q,d+e))


def first(q,d,e):
    return floor(F(q)*(100*EXIT + 85*(d+e))/12000)+1


def next_whole(q,p,d,e):
    return floor(F(85,100)*(p+value(q,d+e))+value(q,EXIT))+1


def exact_bound(q,d,e):
    a=first(q,d,e)
    assert margin(q,a-1,d,e)<=0 and margin(q,a,d,e)>0
    return a


def run():
    checks=0
    table=[]
    for q in MARKS:
        initial=max_amount(q,RESERVE,ENTRY)
        room=max_amount(q,ASSUMED[-1],ENTRY)
        for d in ASSUMED:
            for e in (0,ENTRY):
                u=exact_bound(q,d,e)
                checks+=2
                for p in TARGETS:
                    assert (margin(q,p,d,e)>0)==(p>=u)
                    checks+=1
                table.append(dict(mark=str(q),initial=initial,front_gate=initial>=MINIMUM,
                                  later_room=room,deposit=d,entry=e,
                                  min_mathematical_p=u))
    upper_mark=F((CAP-MINIMUM)*1000,RESERVE+ENTRY)
    assert max_amount(upper_mark,RESERVE,ENTRY)==MINIMUM
    assert max_amount(upper_mark+F(1,10**6),RESERVE,ENTRY)==MINIMUM-1
    assert F("79.20792079")<upper_mark<F("79.20792080")
    assert max_amount(F("61.29"),RESERVE,ENTRY)==510485
    assert max_amount(F("61.29"),1521825,ENTRY)==723662
    assert first(F("61.29"),1521825,ENTRY)==707926
    # This arithmetic example would be blocked earlier by the first check.
    q=F(100)
    assert max_amount(q,RESERVE,ENTRY)==315000
    assert margin(q,620000,767350,0)==F("4175.25")
    assert margin(q,620000,767350,ENTRY)==F("-74.75")
    assert margin(q,620622,767350,ENTRY)==F("-0.11")
    assert margin(q,620623,767350,ENTRY)==F("0.01")
    # Discrete ceiling is only a separate diagnostic. The paper guard uses
    # continuous marks. Do not alter its status with an invented floor.
    whole=[p for p in range(620622,620630)
           if floor(F(97*p,100)) >= next_whole(q,p,767350,ENTRY)]
    assert min(whole)==620626
    return dict(inequality_checks=checks, arithmetic_cases=len(table),edge_cases=12,
                mark_edge=str(upper_mark))


if __name__=="__main__":
    print(run())
