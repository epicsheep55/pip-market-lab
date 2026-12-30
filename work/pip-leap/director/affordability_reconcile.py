"""Final-only paired check of two independent affordability implementations.
Synthetic tests construct their own invented data in memory.
"""
from pathlib import Path
from fractions import Fraction
from hashlib import sha256
from depth_bounds import pair,chain,Unsupported,value,P
from depth_contract import LABELS,bind
import affordability_check as inv
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'engineering'))
import affordability_exact as other


def unpack(x):
    if type(x)is dict:
        if set(x)=={'numerator','denominator'}:
            return Fraction(x['numerator'],x['denominator'])
        return {k:unpack(v)for k,v in x.items()}
    if type(x)is list:return [unpack(y)for y in x]
    return x


def agreement(authorized,confirm):
    seq=list(authorized)
    frames,hashes=bind(seq)
    assert set(frames)==set(LABELS[2:])and len(seq)==16
    assert inv.LOCK==other.SEAL and inv.METHOD==other.METHOD
    assert callable(confirm)and confirm(inv.LOCK,inv.METHOD,hashes)is True
    baseline={}
    for i in range(2,10):
        a,b=frames[f'{i}a'],frames[f'{i}b']
        for route in other.ROUTES:
            coin,role=route.split('-')
            assert role in ('via','direct')
            marks=pair(a,b,coin,role=='via')
            baseline[i,route]=(marks['buy'],marks['same'],marks['later'])
    current=inv.check(seq)
    peer=unpack(other.closed_report(frames,authorize=lambda l,m,f:
        l==inv.LOCK and m==inv.METHOD and frames==f and confirm(l,m,hashes)is True,
        checked_depth=baseline))
    assert peer['baseline_check']=='48 checked'
    peer_cases={(z['start'],z['route'],z['hypothesis']):z for z in peer['rows']}
    assert len(peer_cases)==len(current['cases'])==144
    checks=0
    def same(x,y):
        nonlocal checks
        if type(x)is bool or type(y)is bool:assert x is y
        assert x==y,(x,y)
        checks+=1
    for x in current['cases']:
        k=x['coin']+('-via' if x['via'] else '-direct')
        y=peer_cases[x['start'],k,x['deposit']]
        op=x['ticket']
        if op['original_fits']is None:same(y['opening'],None)
        else:
            for key,alt in [('original_fits','original_fits'),('stake','stake'),
                ('maximum','maximum'),('room_minus_original','difference'),
                ('original_cutoff_usd','original_threshold')]:
                same(op[key],y['opening'][alt])
            same(not op['original_fits'],y['original_cap_breach'])
        for arm,alt in [('original','original'),('resized','adjusted')]:
            mine,theirs=x[arm],y[alt]
            if mine is None:
                same(theirs,None)
                continue
            for a,b in [('amount','principal'),('lot','buy'),('sale','sale')]:
                same(mine[a],theirs['trade'][b])
            if arm=='resized'and mine['lot']:
                try:
                    sell=chain(frames[str(x['start'])+'a']['pools'],x['coin'],x['via'],True)
                    immediate=value(sell,mine['lot'])[0]
                except Unsupported:immediate=None
                same(immediate,theirs['trade']['immediate'])
        if y['adjusted']is not None:
            same(x['result'].get('net'),y['adjusted']['net_change'])
            if 'expenses'in x['result']:
                for a,b in [('opening_fee','entry_fee'),('closing_fee','exit_fee'),('retained_deposit','deposit')]:
                    same(x['result']['expenses'][a],y['adjusted'][b])
                same(x['result']['sign'],'zero'if y['adjusted']['sign']=='even'else y['adjusted']['sign'])
    for dep,mine in current['hypotheses'].items():
        theirs=peer['groups'][str(dep)]['counts']
        for a,b in [('planned','planned'),('confirmed_entry','cost_eligible'),
                    ('priced_round_trip','sales_priced'),('net_complete','net_priced')]:
            same(mine['overall'][a],theirs[b])
        for a,b in [('positive','positive'),('zero','even'),('negative','negative')]:
            same(mine['overall']['outcomes'][a],theirs[b])
    return dict(inputs=hashes,checked_baseline=48,checked_scenarios=144,equalities=checks)
