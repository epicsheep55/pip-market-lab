"""Synthetic adversarial checks for family attribution and rank enumeration."""
from fractions import Fraction as F
from copy import deepcopy
from reference_attribution import attribution
from rank_choices import comparison


def arm(name,leader,chosen,eligible,team='defi',slot=0):
    ask=F(1)
    return dict(slot=slot,category=team,quote='USDT',asset=leader+'USDT',
         comparison=name,bid=ask,ask=ask,yes=12,minimum=5,
         later_bid=(1+chosen/100)*F(500,499),absent_peers='',
         peers=' '.join(x+'USDT'for x in eligible),status='priced',
         count=len(eligible),self_draw=name=='random' and eligible==[leader],
         gross=0,net=chosen,stress=0)


def slate(leader,marks,passing,seed):
    mean=lambda names:sum((marks[j]for j in names),F(0))/len(names)
    whole=marks[leader]
    groups={'rank':passing,'random':[seed],'clearedMean':list(marks)}
    rows=[arm('cash',leader,whole,[])]
    for label,members in groups.items():
        record=arm(label,leader,whole,members)
        record['net']=whole-mean(members)
        record['gross']=record['net']*F(500,499)
        record['stress']=record['gross']*F(199,200)
        rows.append(record)
    return dict(starts=1,records=rows,comparisons=[
        dict(comparison=r['comparison'],net=r['net'])for r in rows])


def reject(fn):
    try:
        fn()
    except (AssertionError,KeyError):
        return
    raise AssertionError('unrecognized bad record')


def exercise():
    book={k:F(v)for k,v in zip('ABCDE',(3,1,-1,2,-4))}
    a=slate('A',book,'ABC','C')
    x=attribution(a)
    assert x['common']['rank']==2 and x['common']['set_gap']==F(4,5)
    assert x['common']['draw_gap']==F(6,5) and x['common']['seeded_gap']==4
    assert x['comparisons']['pass_to_nonpassing']['equal_start_mean']==2
    c=comparison(a)
    assert c['summary']['total']==3 and c['summary']['positive']==2
    assert c['sources']['single residual from published passing gap']==1
    assert c['sources']['same-row seeded gap']==1
    b=slate('A',book,'ABC','A')
    assert not comparison(b)['ready']
    assert attribution(b)['self_draws']==1
    singleton=slate('A',dict(A=F(1)),'A','A')
    assert comparison(singleton)['summary']['tied']==1
    assert all(w['equal_start_mean'] is None for w in attribution(singleton)['comparisons'].values())
    for j,k,v in ((1,'ask',15),(1,'asset','BUSDT'),(1,'peers','AUSDT BUSDT XUSDT'),
                  (3,'peers','AUSDT BUSDT CUSDT DUSDT DUSDT'),(2,'self_draw',True),
                  (1,'minimum',6),(1,'gross',100),(2,'quote','USDC')):
        bad=deepcopy(a)
        bad['records'][j][k]=v
        reject(lambda:attribution(bad))
    bad=deepcopy(a)
    bad['records'].append(bad['records'][1])
    reject(lambda:attribution(bad))
    absent=deepcopy(a)
    absent['records'][3]['status']='missing'
    x=attribution(absent)
    assert x['common'] is None and x['arms']['random']['all_priced']==4
    assert comparison(absent)['ready']
    absent['records'][1]['status']='missing'
    assert not comparison(absent)['ready']
    # Alone, the two missing member marks are not picked out by one family sum.
    b['records'].append(arm('score10','B',F(1),[]))
    assert comparison(b)['summary']['low']==-1
    b['records'].append(arm('score11','C',F(0),[]))
    reject(lambda:comparison(b))
    # Swap a nonseed nine and eight. Family margins stay identical.
    book['D'],book['E']=book['E'],book['D']
    changed=slate('A',book,'ABC','C')
    assert attribution(changed)['common']==attribution(a)['common']
    assert book['C']-book['D']>0 and book['C']-book['E']<0
    print('All checks passed: independent score covers, support, gap identities and refusal cases.')


if __name__=='__main__':
    exercise()
