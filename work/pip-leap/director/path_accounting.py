"""Secondary accounting only. Caller supplies all 18 explicitly released normalized packets.
Neither clock accuracy nor pool identity can be established from normalized amounts alone.
"""
from depth_contract import bind,scheduled,LABELS,TOKENS
from depth_bounds import P,FEES,LOCK,LAM,hurdle,chain,pair,value,positive,need
from fractions import Fraction
from math import ceil
from collections import Counter
from pathlib import Path
from hashlib import sha256
import json


def symmetric(qd,qv,yd,yv):
    need(all(map(positive,(qd,qv,yd,yv))),'positive integer atoms only')
    rd,rv=Fraction(yd,qd),Fraction(yv,qv)
    amount=(qd-qv)*(rd+rv)/2
    rate=(rd-rv)*(qd+qv)/2
    delta=yd-yv
    assert amount+rate==delta
    limit=ceil(abs(delta)/LAM)-1 if delta else None
    if limit is not None:
        assert limit*LAM<abs(delta)<=(limit+1)*LAM
    return dict(delta=delta,amount=amount,rate=rate,extra_lamports_strict=limit)


def explain_path(start,finish,coin,via,mode,prior):
    need(mode in ('same','later') and type(via)is bool,'named phase')
    need(prior['role']==('via WSOL' if via else 'direct') and prior['token']==coin,'path identity')
    y=prior[mode]
    if y is None:
        return dict(reason=prior['issues'].get(mode,prior['issues'].get('buy','not supported')))
    legs=chain(start['pools'],coin,via)
    q=prior['buy']
    assert value(legs,P)[0]==q
    end=start if mode=='same' else finish
    reverse=chain(end['pools'],coin,via,True)
    assert value(reverse,q)[0]==y
    total,curve,fee_spot,spot=value(legs+reverse,P)
    assert y==total and 0<y<=curve<fee_spot<=spot
    if mode=='same':
        assert spot==P and y<P
    breakdown=dict(spot=spot,fee_drag=spot-fee_spot,size_drag=fee_spot-curve,integer_drag=curve-y)
    assert breakdown['spot']-sum(w for k,w in breakdown.items()if k!='spot')==y
    assert hurdle(0)['fits'] and hurdle(LOCK)['fits']
    reuse=y-P-LAM*FEES
    locked=y-hurdle(LOCK)['required']
    assert reuse==y-729791 and reuse-locked==LOCK*LAM
    return dict(acquired=q,proceeds=y,breakdown=breakdown,after_network=reuse,after_retained=locked)


def one_cell(start,finish,coin):
    need(coin in TOKENS and start['slot'][-1]=='a' and finish['slot']==start['slot'][0]+'b','wrong cell')
    original=[pair(start,finish,coin,v)for v in (False,True)]
    cell=dict(start=int(start['slot'][0]),token=coin)
    for mode in ('same','later'):
        direct,via=[explain_path(start,finish,coin,bool(i),mode,r)for i,r in enumerate(original)]
        result=dict(direct=direct,via=via,matched='proceeds'in direct and 'proceeds'in via)
        if result['matched']:
            terms=symmetric(direct['acquired'],via['acquired'],direct['proceeds'],via['proceeds'])
            assert direct['after_network']-via['after_network']==terms['delta']
            assert direct['after_retained']-via['after_retained']==terms['delta']
            d,v=direct['breakdown'],via['breakdown']
            other={k:d[k]-v[k] if k=='spot' else v[k]-d[k] for k in d}
            assert sum(other.values())==terms['delta']
            result.update(amount_rate=terms,curve_terms=other)
        cell[mode]=result
    return cell


def end_only(all_releases):
    frames,digests=bind(all_releases)
    need(set(frames)==set(LABELS),'all 18 explicit handoffs required')
    for k,x in frames.items():
        if x['clock'] is not None:
            need(-60<=x['clock']-scheduled(k)<92,'ambiguous receipt boundary')
    rows=[one_cell(frames[str(i)+'a'],frames[str(i)+'b'],coin)
          for i in range(1,10) for coin in TOKENS]
    assert len(rows)==27 and len({(r['start'],r['token'])for r in rows})==27
    counts={}
    for phase in ('same','later'):
        def kind(x):
            if not x['matched']:return 'unpaired'
            d=x['amount_rate']['delta']
            return 'direct_higher' if d>0 else 'via_higher' if d<0 else 'tie'
        counts[phase]=Counter(kind(r[phase])for r in rows)
        assert sum(counts[phase].values())==27
    return dict(scope='Secondary arithmetic only, proceeds in micro-USDC. Rates depend on lot size.',
                approved_hashes=digests,counts=counts,rows=rows)


def encode_fraction(x):
    if type(x)is Fraction:
        return {'numerator':x.numerator,'denominator':x.denominator}
    raise TypeError(type(x))


def emit(all_releases):
    # Called only after the final explicit handoff. No input scanning.
    output=end_only(all_releases)
    raw=(json.dumps(output,default=encode_fraction,indent=2,sort_keys=True)+'\n').encode()
    path=Path(__file__).with_name('path-explanation-09.json')
    if path.exists():
        need(path.read_bytes()==raw,'prior output differs')
    else:
        with path.open('xb')as f:f.write(raw)
    return sha256(raw).hexdigest(),output['counts']
