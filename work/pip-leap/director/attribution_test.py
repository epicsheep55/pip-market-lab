"""Independent synthetic tests for local, idle and carried value attribution."""
from attribution_read import *
from dataclasses import replace
from copy import deepcopy
from itertools import permutations
BASE_MARK=F('61.29')
BRIDGE=('RAY','bridge','open')

def made(index,p=BASE_MARK,q=BASE_MARK,sale=729791):
    rows={}
    for key in TERMS:
        d=BASIS[key[2]]
        n=None if p is None else min(723662,floor(F(820000)-p*F(50000+d,1000)))
        measured=None if n is None or n<MIN else n
        if measured is None:rows[key]=Terms(None,None,None,None)
        elif sale is None:rows[key]=Terms(measured,987,None,None)
        elif q is None:rows[key]=Terms(measured,987,None,None)
        else:
            net=F(1000*(sale-measured))-p*(50000+d)-q*50000
            rows[key]=Terms(measured,987,sale,net/1000)
    return Window(index,p,q,index*7000,index*7000+1020,index*10000,index*10000+500,rows)

def package(windows):
    obj=dict(openings=[],rows=[],through=windows[-1].index,
             original=723662,minimum=420000,limit=820000,fee=50000,case=dict(BASIS))
    obj['openings'].append(dict(index=2))
    obj['rows'].append(dict(index=2,deliberately_unread=True))
    for w in windows:
        obj['openings'].append(dict(index=w.index,begin=str(w.opening)if w.opening else None,
              end=str(w.ending)if w.ending else None,first_time=w.start_time,second_time=w.end_time,
              first_slot=w.start_slot,second_slot=w.end_slot))
        for (asset,style,case),leg in w.rows.items():
            r=dict(index=w.index,asset=asset,style=style,case=case,size=leg.size,
                   original={'stage':'priced','sale':9999999999})
            if leg.sale is None:
                r.update(state='omitted',leg=dict(stage='unsupported',quantity=leg.acquired))
            else:
                r.update(state='complete',leg=dict(stage='priced',quantity=leg.acquired,sale=leg.sale),
                         outcome=dict(sale=leg.sale,before_charges=leg.sale-leg.size,
                                      after_deposit=str(leg.entry_net)))
            obj['rows'].append(r)
    return obj

def submit(data,prior=None):
    raw=json.dumps(data,sort_keys=True).encode()
    return verify(raw,sha256(raw).hexdigest(),data['through'],prior)

def thresholds():
    assertions=0
    for d in BASIS.values():
        for y in (F(8000,101),F((LIMIT-MIN)*1000,d+FEE),F((LIMIT-ORIGINAL)*1000,d+FEE)):
            for eps in (-1,0,1):
                p=y+F(eps,10**30)
                n,cap,reasons=admission(Balance(),p,d)
                assert bool(reasons)==(p>F(8000,101))
                assert (not reasons)==(n>=MIN and n+(FEE+d)*p/1000<=cap
                            and MIN+(5000000+FEE)*p/1000<=cap)
                assertions+=1
    assert amount(F(8000,101),1521825)==695499
    assert cents(F('8284990'))==828 and cents(F('8285000'))==829
    x=made(3,q=F('61.30'),sale=823065)
    row,_=single(BRIDGE,Balance(),x)
    assert row['recorded']==F('.84575') and row['local_contribution']==F('-14.8725')
    assert row['local_active']==F('85.1275') and row['local_idle']==100
    assert row['sign_flip'] and row['displayed_delta_cents']==0
    assert single(BRIDGE,Balance(),made(3,p=F(80),sale=None))[0]['status']=='rejected'
    assert single(BRIDGE,Balance(),made(3,p=F(80),q=None))[0]['status']=='unknown'
    for dt in (899,900,1140,1141):
        obs=replace(x,end_time=x.start_time+dt)
        assert (single(BRIDGE,Balance(),obs)[0]['status']=='priced')==(dt in (900,1140))
    return assertions

def seven(sales=None,q=BASE_MARK):
    s=sales or [150000,418000]+[729791]*5
    return [made(i,sale=amount,q=(q if i==9 else BASE_MARK))for i,amount in enumerate(s,3)]

def run_stress():
    base=seven()
    less=seven([150000,417999]+[729791]*5)
    def final(values):
        return chain(BRIDGE,values)['full_result']
    a=final(base)
    b=final(less)
    assert a['charged']==7 and b['charged']==2
    assert a['contribution']==F('-984854.65425') and b['contribution']==a['contribution']-1
    assert a['end_cents']==b['end_cents']==730
    assert evaluate(base)['reset_counts']==evaluate(less)['reset_counts']=={'priced':84}
    assert chain(BRIDGE,base)['periods'][2]['cap']==F('729514.534575')
    assert chain(BRIDGE,less)['periods'][2]['cap']==F('729514.434575')
    worse=base.copy()
    worse[3]=made(6,sale=None)
    miss=chain(BRIDGE,worse)
    assert miss['failed_at']==6 and miss['full_result']is None
    assert miss['last_resolved']['cash']==6793905 and miss['last_resolved']['native']==8178175
    low=less.copy()
    low[3]=made(6,sale=None)
    assert final(low)==b
    low[3]=replace(low[3],end_slot=low[3].start_slot)
    assert chain(BRIDGE,low)['failed_at']==6
    blocked=base.copy()
    blocked[0]=made(3,p=F(80),q=F(80))
    z=chain(BRIDGE,blocked)
    assert z['periods'][1]['account']=='two' and z['full_result']['charged']==6
    assert z['full_result']['change']==F('-592163.65425')
    assert z['full_result']['contribution']==F('-405063.65425')
    checked=0
    distributions={}
    for q in map(F,('61.29','61.292','61.296','61.30')):
        signs=Counter()
        for i,j in permutations(range(7),2):
            sales=[729791]*7
            sales[i]=150000
            sales[j]=418000
            good=final(seven(sales,q))
            sales[j]-=1
            bad=final(seven(sales,q))
            omitted=6-max(i,j)
            assert good['charged']==7 and bad['charged']==7-omitted
            difference=good['liquid']-bad['liquid']
            assert difference==1+omitted*(6129-100*q)
            assert difference==good['contribution']-bad['contribution']
            signs[sign(difference)]+=1
            checked+=1
        distributions[q]=[signs[1],signs[0],signs[-1]]
    assert list(distributions.values())==[[42,0,0],[40,2,0],[22,0,20],[12,10,20]]
    return checked

def expect_bad(fn):
    try:fn()
    except (ValueError,KeyError,TypeError):return
    raise AssertionError('accepted malformed data')

def schema_stress():
    good=seven()
    raw=package(good)
    prior=None
    for i in range(1,8):
        res=submit(package(good[:i]),prior)
        assert res['released_resets']==12*i
        assert res['complete_chains']==(12 if i==7 else 0)
        prior=res['links']
    assert res['results']==evaluate(good)['results']
    # Neither the unrelated pair 2 nor the original unadjusted price can
    # change any status, balance or lot.
    alternative=deepcopy(raw)
    alternative['rows'].pop(0)
    alternative['openings'].pop(0)
    for row in alternative['rows']:row['original']={'stage':'not priced'}
    assert submit(alternative)['results']==res['results']
    changes=0
    for mutate in [
        lambda x:x['rows'].pop(),
        lambda x:x['rows'].append(x['rows'][1]),
        lambda x:x['openings'].append(x['openings'][-1]),
        lambda x:x.update(through=8),
        lambda x:x.update(fee=50001),
        lambda x:x['rows'][1].update(size=1),
        lambda x:x['rows'][1]['leg'].update(quantity=True),
        lambda x:x['rows'][1].update(case='x'),
        lambda x:x['rows'][1].update(state='omitted'),
        lambda x:x['rows'][1]['leg'].update(sale=123),
        lambda x:x['rows'][1]['outcome'].update(after_deposit='1'),
        lambda x:x['rows'][1]['outcome'].update(sale=0),
        lambda x:x['rows'][1]['outcome'].update(before_charges=0),
        lambda x:x['openings'][1].update(begin=61.29),
        lambda x:x['openings'][1].update(first_time=True),
        lambda x:x['rows'][1]['leg'].update(quantity=988),
        lambda x:x['openings'][1].update(end='1/0')
    ]:
        bad=deepcopy(raw)
        mutate(bad)
        expect_bad(lambda:submit(bad))
        changes+=1
    # Previous releases bind exact prior summaries even if prices stay equal.
    changed=deepcopy(raw)
    changed['rows'][1]['original']['sale']+=1
    expect_bad(lambda:submit(changed,submit(package(good[:-1]))['links']))
    assert submit(package(good[:2]+[made(5,sale=None)]+good[3:]))['complete_chains']==0
    zeros=package([made(3,p=F(80),q=None)])
    assert submit(zeros)['reset_counts']=={'unknown':12}
    return changes+1

def check():
    return dict(threshold_vectors=thresholds(),order_pairs=run_stress(),
                malformed_or_changed=schema_stress(),number_of_prefixes=7)

if __name__=='__main__':print(check())
