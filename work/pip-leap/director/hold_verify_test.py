"""No public readings consumed. Deterministic fixtures only."""
from hold_verify import *
from depth_contract_test import example,seal
from depth_bounds import Q
from copy import deepcopy


def full():
    return [seal(s)for s in LABELS[2:]]


def blank(name):
    old=example(name)
    old.update(bank=None,clock=None,pools={k:dict(ok=False,why='no bank')for k in old['pools']})
    return seal(name,old)


def checks():
    n=0
    def test(x):
        nonlocal n
        assert x
        n+=1
    test(len(tuple(timetable()))==24)
    test(scheduled('9b')-scheduled('2a')==51420)
    test([scheduled(b)-scheduled(a)for k,a,b in timetable()if k=='next']==[6000,8400,7200,6000,8400,8400,6000])
    test(accounting(P)['fee_room']is None)
    test(accounting(P+1)['fee_room']==8)
    levels=accounting(P)['terms']
    test(levels['low']['min_cover']==724275)
    test(levels['reuse']['min_cover']==729791 and levels['reuse']['strict_positive']==729792)
    test(levels['deposit']['min_cover']==776822)
    test(levels['deposit']['entry']==F('773757.3815'))
    for z in (P-1,P,P+1,P+6129,P+6130,776821,776822,823064,2**64-1):
        a=accounting(z)
        for code,(fee,dep) in fees.items():
            test((z*100000-P*100000-6129*(2*fee+dep))==100000*a['terms'][code]['gain'])
        test((a['fee_room'] is None)==(z<=P))
    for length in range(17):
        out=check(full()[:length])
        test(out['complete']==(length==16))
        for coin in names:
            rows=out['results'][coin]
            phases=rows['phases']
            test((len(rows.get('rows',[]))==24)==(length==16))
            test(phases['same']['priced']==(length+1)//2)
            test(phases['short']['priced']==length//2)
            test(phases['next']['priced']==max(0,(length+1)//2-1))
            test(phases['full']['priced']==int(length==16))
            test(rows['common']['matched']==max(0,(length+1)//2-1))
            test((rows['long_minus_eight']is None)==(length<16))
            if length==16:
                for row in rows['rows']:
                    test(row['status']=='modeled' and row['output']<P)
    for j,label in enumerate(LABELS[2:]):
        seq=full()
        seq[j]=blank(label)
        out=check(seq)
        for coin in names:
            rows=out['results'][coin]
            test(rows['long_minus_eight']is None)
            for x in rows['rows']:
                expected=(x['origin']!=label and x['end']!=label)
                test(('output'in x)==expected)
    offset=lambda label,z:dict(example(label),clock=scheduled(label)+z)
    for entry,exit,valid in ((-60,60,True),(-60,61,False),(60,-60,True),(61,-60,False)):
        out=check([seal('2a',offset('2a',entry)),seal('2b',offset('2b',exit))])
        test(bool(out['results']['WSOL']['phases']['short']['priced'])==valid)
    for seq in ([seal('1a')],[seal('2a',offset('2a',92))],[seal('2a'),seal('2a')]):
        try:check(seq)
        except Unsupported:
            test(True)
        else:
            raise AssertionError('invalid receipt accepted')
    for k in ('WSOL-USDC','JUP-USDC','RAY-USDC','PYTH-USDC'):
        first=example('2a')
        first['pools'][k]=dict(ok=False,why='synthetic')
        out=check([seal('2a',first)]+full()[1:])
        for coin in names:
            test(out['results'][coin]['phases']['full']['priced']==int(coin+'-USDC'!=k))
    print(n,'offline synthetic checks passed, no observations.')


if __name__=='__main__':
    checks()
