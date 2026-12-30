"""No data inputs. A synthetic prospective schedule for the receipt gate."""
from depth_contract import *
from copy import deepcopy


def example(label):
    pools={}
    q=1<<64
    for i,(key,(a,b)) in enumerate(PAIRS.items()):
        if i%2:a,b=b,a
        pools[key]=dict(ok=True,t0=a,t1=b,d0=9 if a=='WSOL'else 6,
             d1=9 if b=='WSOL'else 6,fee=2000,tick=0,spacing=64,
             lower=q,upper=q+q//1000,sqrt=q+q//10000,liquidity=10**13,
             usable0=10**10,usable1=10**10)
    return dict(slot=label,clock=scheduled(label),bank=100+LABELS.index(label),
                rent=1_000_000 if label=='1a' else None,pools=pools)


def seal(label,record=None,raw=None):
    raw=raw if raw is not None else json.dumps(record or example(label)).encode()
    return label,sha256(raw).hexdigest(),raw


def rejects(seq):
    try:
        bind(seq)
    except (Unsupported,ValueError):
        return
    raise AssertionError('bad packet accepted')


def check():
    all_slots=[seal(t)for t in LABELS]
    out=coverage(all_slots)
    assert out['leg_occurrences']==dict(priced=243)
    for phase in ('buy','same','later'):
        assert out['route_support'][phase+'_observed']==54
        assert out['matched_support'][phase+'_observed']==27
    early=coverage(all_slots[:1])
    assert len(early['events'])==6 and early['leg_occurrences']==dict(priced=18)
    assert 'later_possible' not in early['matched_support']
    head=all_slots[0]
    rejects([head,head])
    rejects([('1b',head[1],head[2])])
    rejects([('1a','0'*64,head[2])])
    rejects([seal('1a',raw=b'{"slot":"1a","slot":"1a"}')])
    rejects([seal('1a',raw=b'{"slot":"1a","clock":NaN}')])
    for change in [dict(rent=999),dict(clock=True),dict(bank=None),dict(pools={}),
                   dict(clock=scheduled('1b')-61),dict(clock=scheduled('1b')+93)]:
        rejects([seal('1b',dict(example('1b'),**change))])
    for change in [dict(fee=-1),dict(sqrt=1.0),dict(sqrt=True),dict(t0='BTC'),
                   dict(liquidity=0),dict(d0=7),dict(spacing=0)]:
        first=example('1a')
        first['pools']['WSOL-USDC'].update(change)
        rejects([seal('1a',first)])
    for earlier,later,ok in [(61,-60,False),(60,-60,True),(-60,60,True),(-60,61,False)]:
        a,b=example('1a'),example('1b')
        a['clock']+=earlier
        b['clock']+=later
        out=coverage([seal('1a',a),seal('1b',b)])
        assert out['matched_support']['later_observed']==(3 if ok else 0)
    b=example('1b')
    b['pools']['WSOL-USDC']=dict(ok=False,why='synthetic missing bridge')
    out=coverage([head,seal('1b',b)])
    assert out['matched_support']['later_observed']==0
    assert out['route_support']['later_observed']==3
    assert out['leg_occurrences']==dict(priced=24,unsupported=3)
    a=example('1a')
    a['pools']['WSOL-USDC']=dict(ok=False,why='synthetic missing bridge')
    out=coverage([seal('1a',a),all_slots[1]])
    assert out['matched_support']['buy_observed']==0
    assert out['leg_occurrences']==dict(priced=9,unsupported=3,unattempted=15)
    assert 'later_possible' not in coverage([all_slots[1]])['matched_support']
    print('Synthetic only. 18 readings, 54 paths, 27 pairs, 243 legs. Receipt gate and failure cases passed.')


if __name__=='__main__':
    check()
