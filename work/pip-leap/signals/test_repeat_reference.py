"""Synthetic-only checks of the independent repeat reference. Run from any directory."""
from dataclasses import replace
from fractions import Fraction as Q
from itertools import product
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from repeat_reference import (EMPTY, Pick, analyze, control, mean, priced, transition,
                              validate, ZERO, TOL)


def pick(base,gross=0,quote='USDT'):
    return Pick(base,quote,Q(100),None if gross is None else Q(100)+Q(gross))


def atnet(base,net,quote='USDT'):
    return Pick(base,quote,Q('99.8'),Q(100)+Q(net))


def packet(*p):
    assert 0 <= len(p) <= 9
    return p + (None,)*(9-len(p))


A,B,C,D,E = [pick(x) for x in 'ABCDE']


def blind():
    return {
        7:packet(pick('A',0,'USDC'),B),
        8:packet(A,B),
        9:packet(pick('A',-1),B,pick('C',1)),
        10:packet(pick('A',None),pick('B',1)),
        11:packet(A),
        12:EMPTY,
        13:packet(B,C),
        14:packet(C,B),
        15:None,
        16:packet(A,B),
        17:packet(A,B),
        18:packet(pick('A',1),pick('D',-2),pick('E','0.5'))
    }


def shape(windows):
    return [[(e.team,e.pick.base,e.pick.quote,e.prior) for e in w.events]
            for w in windows]


def check_blind():
    raw = blind()
    w = transition(raw,18)
    res = analyze(raw,18,simulated=True,exact=True)
    assert res['status'] == {'complete':5,'unresolved':1,'invalid_current':1,
                             'invalid_history':2,'empty':1}
    assert res['remaining'] == 42 and [x['remaining'] for x in res['halves']] == [16,26]
    assert res['halves'][1]['delta'] is None
    assert res['support'] == [9,11,13,14,18]
    assert [x['K'] for x in res['starts']]==[3,1,2,2,3]
    assert [x['r'] for x in res['starts']]==[2,1,0,0,1]
    assert res['eligible']==dict(leaders=13,repeats=6,changed=1,distinct_bases=5,
                                 repeated_bases=['A','B'])
    assert res['scored']==dict(leaders=11,repeats=4,changed=1,distinct_bases=5,
                               repeated_bases=['A','B'])
    assert w[0].events[0].prior==((7,'USDC'),(8,'USDT'))
    assert w[-1].events[0].prior==((16,'USDT'),(17,'USDT'))
    assert res['outcomes']==dict(positive=3,zero=0,negative=8)
    assert res['skipped_outcomes']==dict(positive=1,zero=0,negative=3)
    assert res['start_signs']['delta']==dict(positive=2,zero=2,negative=1)
    assert [s['delta'] for s in res['starts']]==list(map(Q,['.466','.2',0,0,'-.266']))
    assert res['original']==Q(-3499,15000) and res['skip']==Q(-2299,15000)
    assert res['gross']==ZERO and res['avoided_cost']==res['delta']==Q('.08')
    assert res['pooled_delta']==Q('.8')/11
    assert res['muted']=={'A':Q(1,75),'B':Q(1,15)}
    assert res['best_starts']==[9] and res['drop_best']==Q('-.0165')
    assert res['mixed']==Q('-.12475') and res['mixed_count']==2
    assert res['expected']==Q(4099,45000) and res['adjusted']==Q(-499,45000)
    assert res['control_variance']==Q(21414086,2025000000)
    exact = res['exact']
    assert (exact['below'],exact['ties'],exact['above'])==(4,1,4)
    assert exact['at_least']==Q(5,9)
    sim = res['simulation']
    assert sim['draws']==10000 and sim['below']+sim['ties']+sim['above']==10000
    assert sim==control(w)
    return res


def check_expiry_and_outcomes():
    raw=blind()
    w=transition(raw,18)
    for s in range(7,19):
        variant = {**raw,s:None}
        revised = transition(variant,18)
        for a,b in zip(w,revised):
            if s <= b.start <= s+2:
                assert b.status.startswith("invalid")
            else:
                assert a==b
    for s,block in raw.items():
        if not block:
            continue
        for team,p in enumerate(block):
            if p is None:
                continue
            for sale in (None,Q(-2),Q(0),Q(3),Q(3000)):
                new = list(block)
                new[team] = replace(p,sale=sale)
                revised = transition({**raw,s:tuple(new)},18)
                assert shape(revised)==shape(w)
                assert all(a==b for a,b in zip(w,revised) if a.start!=s)
                if sale is None and s in (9,11,13,14,18):
                    assert revised[s-9].status=='unresolved'
    for value,mean_effect in [(-1,Q('.1')),(1,Q(-199,3000)),(Q(101,499),ZERO)]:
        revised = {**raw,10:packet(pick('A',value),pick('B',1))}
        assert analyze(revised,18)['delta']==mean_effect
    # A9 already suffices at 11. Move the test leader to 12 to isolate A10.
    shifted={**raw,11:EMPTY,12:packet(A)}
    assert transition(shifted,18)[3].events[0].repeat
    assert not transition({**shifted,10:packet(None,B)},18)[3].events[0].repeat
    assert transition({**shifted,10:None},18)[3].status=='invalid_history'
    bad_packets = [(A,)*8,packet(A,replace(A,quote='USDC')),
                   packet(replace(A,certified=False)),packet(replace(A,base=' A')),
                   packet(replace(A,quote='USD')),packet(replace(A,ask=Q(0))),packet('A')]
    for bad in bad_packets:
        assert validate(bad)
        test=transition({**raw,9:bad},18)
        assert [x.status for x in test[:3]]==['invalid_current','invalid_history','invalid_history']
        assert test[3].status=='empty'


def check_boundaries():
    raw={s:packet(A) for s in range(7,61)}
    for j in (7,8,34,59):
        raw[j]=None
    raw[11]=raw[37]=EMPTY
    raw[12]=raw[38]=packet(pick('A',None))
    out=analyze(raw,60)
    assert [len(x['support']) for x in out['halves']]==[21,20]
    assert out['status']==dict(invalid_current=2,invalid_history=5,
                               unresolved=2,empty=2,complete=41)
    assert [w.start for w in transition(raw,60) if w.bad_inputs]==[9,10,34,35,36,59,60]
    all_empty={s:EMPTY for s in range(7,61)}
    out=analyze(all_empty,60,simulated=True,exact=True)
    assert out['delta'] is None and out['mixed'] is None and out['status']=={'empty':52}
    assert out['simulation']['at_least'] is None and out['exact']['draws']==0
    assert analyze({},8)['status']=={}
    assert analyze({},9)['status']=={'invalid_current':1}
    invalid={**all_empty,9:None,10:None,11:None,12:None}
    assert analyze(invalid,60)['status']==dict(invalid_current=4,invalid_history=2,empty=46)
    raw={7:packet(pick('A',None)),8:EMPTY,9:packet(A)}
    one=analyze(raw,9,exact=True)
    assert one['delta']==Q('.2') and one['drop_best'] is None
    assert one['exact']['at_least']==1 and one['muted']=={'A':ZERO}
    swap=transition({7:packet(A),8:packet(A),9:packet(pick('A',0,'USDC'))},9)
    assert swap[0].events[0].changed and len(swap[0].events[0].prior)==2


def check_category_and_weights():
    A_C=pick('A',0,'USDC')
    seq=[packet(A),packet(A),packet(A_C),packet(None,A_C),packet(A),
         packet(A_C),packet(A_C),packet(A_C),packet(A),packet(None,A_C),
         packet(B),packet(A)]
    raw=dict(enumerate(seq,7))
    for s,g in enumerate([1,2,-3,4,-5,6,-7,8,-9,10],9):
        raw[s]=tuple(atnet('X'+p.base,g,p.quote) if p else None for p in raw[s])
    raw[7]=raw[8]=packet(atnet('XA',0))
    w=transition(raw,18)
    assert [int(x.events[0].repeat) for x in w]==[1,0,1,1,1,1,1,0,0,0]
    assert [int(x.events[0].changed) for x in w]==[1,0,1,1,1,0,1,0,0,0]
    assert analyze(raw,18)['delta']==Q('.4')
    raw={s:EMPTY for s in range(7,61)}
    raw[8]=packet(A,B,C,D)
    raw[9]=packet(*(atnet(x,'-1.25') for x in 'ABCD'),atnet('E',0))
    raw[10]=packet(atnet('A','.75'))
    raw[34]=packet(atnet('X',0))
    raw[35]=packet(atnet('X',-1))
    for s in (36,37,38):
        raw[s]=packet(atnet('X','.75'))
    out=analyze(raw,60,exact=True)
    assert out['best_starts']==[9,35] and out['drop_best']==Q(-1,3)
    assert out['delta']==Q(-1,7) and out['pooled_delta']==Q(3,11)
    assert [h['delta'] for h in out['halves']]==[Q(1,12),Q(-5,16)]
    raw={7:EMPTY,8:EMPTY,9:packet(A,B),
         10:packet(atnet('A',-8,'USDC'),atnet('B',2,'USDC')),
         11:packet(None,atnet('A',1,'USDC')),12:packet(atnet('A',-2)),
         13:packet(atnet('E',0),atnet('B',0))}
    out=analyze(raw,13,exact=True)
    assert out['delta']==1 and out['muted']=={'A':Q('-.2'),'B':Q('1.2')}
    # Exact zero is distinct from a near tie in marks. Apply TOL to control only.
    for eps,ties in [(TOL,2),(TOL*2,2),(TOL*3,1)]:
        raw={7:EMPTY,8:packet(A),9:packet(atnet('A',0),atnet('B',eps))}
        out=analyze(raw,9,exact=True)
        assert out['outcomes']==dict(positive=1,zero=1,negative=0)
        assert out['exact']['ties']==ties


def differential():
    # An independent last-seen state keyed by team and base, retaining both quotes.
    # The reference instead scans just the two scheduled raw decisions on each call.
    choices=(None,EMPTY,packet(A),packet(pick('A',0,'USDC')),packet(None,A),packet(A,B))
    cases=0
    for sequence in product(choices,repeat=4):
        raw=dict(enumerate(sequence,7))
        last_bad=0
        last={}
        expected=[]
        for s,row in raw.items():
            if row is None:
                last_bad=s
            bits=[]
            for t,p in enumerate(row or EMPTY):
                if p is None:
                    continue
                h=last.setdefault((t,p.base),{})
                bits.append((max(h.values(),default=0)>=s-2,
                             any(j>=s-2 and quote!=p.quote for quote,j in h.items())))
                h[p.quote]=s
            if s>=9:
                expected.append(None if last_bad>=s-2 else bits)
        actual=[None if w.bad_inputs else [(e.repeat,e.changed) for e in w.events]
                for w in transition(raw,10)]
        assert expected==actual
        cases+=1
    return cases


def display(obj):
    if isinstance(obj,Q):
        return str(obj)
    raise TypeError(type(obj))


if __name__=='__main__':
    res=check_blind()
    check_expiry_and_outcomes()
    check_boundaries()
    check_category_and_weights()
    cases=differential()
    result={k:v for k,v in res.items() if k not in ('starts','halves')}
    result['differential_panels']=cases
    print(json.dumps(result,default=display,indent=2))

