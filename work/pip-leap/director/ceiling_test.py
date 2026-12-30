"""Synthetic tests for an observation-independent upper bound. No input data."""
from copy import deepcopy
from ceiling_holdout import judge,sha256,F,json


def make(start=15,gains=(1,-2),team='ai'):
    members=[dict(symbol=f'{team.upper()}{i}USDT',ask=499,
                  later_bid=500+5*z if z is not None else None)
             for i,z in enumerate(gains)]
    return dict(start=start,status='complete',groups=[
        dict(category=team,quote='USDT',leader=members[0]['symbol'],members=members)])


def seal(items):
    data=json.dumps(dict(slots=items),ensure_ascii=False).encode()
    return data,sha256(data).hexdigest()


def run(items):
    return judge(*seal(items))


def reject(items):
    try:
        run(items)
    except (ValueError,KeyError):
        return
    raise AssertionError('bad fixture accepted')


def test():
    empty=[dict(start=i,status='empty',groups=[])for i in range(15,61)]
    assert run(empty)['verdict']=='no positive selection'
    assert run(empty[:1])['verdict']=='pending'
    v=run([make()]+empty[1:])
    assert v['ceiling']==F(1,46)
    v=run([make(gains=(None,1))]+empty[1:])
    assert v['ceiling']is None and v['available_witness']==F(1,46)
    assert v['verdict']=='positive hindsight witness'
    assert run([make(gains=(-1,None))]+empty[1:])['verdict']=='unresolved'
    assert run([make(gains=(None,))]+empty[1:])['verdict']=='unresolved'
    assert run([dict(start=15,status='invalid',groups=[])]+empty[1:])['verdict']=='unresolved'
    groups=make(gains=(-1,-1))
    groups['groups']+=make(gains=(1,2),team='defi')['groups']
    v=run([groups,make(16,(-1,-3))]+empty[2:])
    assert v['ceiling']==F(-1,92)
    assert v['starts'][0]['choices']==4
    assert len(v['starts'][0]['groups'][0]['witness'])==2
    reused=make(gains=(1,2))
    reused['groups'].append(dict(reused['groups'][0],category='defi'))
    assert run([reused]+empty[1:])['ceiling']==F(2,46)
    assert run([make(gains=(0,0))]+empty[1:])['ceiling']==0
    for bad in (empty[1:], empty+empty[:1],[empty[0],empty[0]],
                [dict(start=15,status='complete',groups=[])],
                [dict(make(),status='invalid')],[dict(make(),start=15.0)]):
        reject(bad)
    for field,value in [('ask',0),('later_bid',True),('symbol','XUSDC'),('ask','NaN'),
                        ('symbol','AI1USDT'),('symbol','UNKNOWNUSDT')]:
        x=make()
        x['groups'][0]['members'][0][field]=value
        reject([x])
    x=make()
    x['groups']+=deepcopy(x['groups'])
    reject([x])
    copy=make()
    copy['groups'][0]['members'][0]['later_bid']=None
    assert 'available_best'not in run([copy])['starts'][0]
    old=seal(empty[:1])
    assert judge(*seal(empty),previous=old)['empty']==46
    for f in [lambda:judge(*seal([copy]),previous=old),
              lambda:judge(old[0],'0'*64),
              lambda:judge(b'{"slots":[],"slots":[]}',sha256(b'{"slots":[],"slots":[]}').hexdigest())]:
        try:
            f()
        except ValueError:
            continue
        raise AssertionError('unrecognized receipt change')
    # Exhaust all deterministic choices for small, varied slates.
    from itertools import product
    cases=0
    for left,right in product(product([-8,0,5],repeat=2),product([-8,0,5],repeat=3)):
        best=max(F(a+b,2*46)for a,b in product(left,right))
        x=make(gains=left)
        x['groups']+=make(gains=right,team='defi')['groups']
        assert run([x]+empty[1:])['ceiling']==best
        cases+=1
    print('All receipt checks passed and',cases,'menu configurations matched enumeration.')


if __name__=='__main__':
    test()
