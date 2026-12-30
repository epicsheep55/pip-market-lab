"""Independent permutations and missingness stress tests for r6. No new inputs."""
import itertools
from decimal import Decimal
import r6

def run():
    if not __debug__: raise ValueError('Enable assertions')
    rows,bids=r6.fixture()
    plan=r6.freeze(r6.START,rows)
    shuffled=0
    for permutation in itertools.permutations(rows):
        assert r6.freeze(r6.START,permutation)==plan
        shuffled+=1
    assert shuffled==5040
    masks=0
    for mask in itertools.product((False,True),repeat=len(bids)):
        subset=tuple(b for b,on in zip(bids,mask) if on)
        result=r6.evaluate(plan,plan.at+1_020_000,subset)
        g=result['groups'][0]
        assert result['seal']==plan.digest
        assert set(result['missing'])=={b.key.symbol for b,on in zip(bids,mask) if not on}
        assert g['qualifiers']==['A','B'] and g['nines']==['C']
        requirements={'ten_minus_nine':(0,2),'leader_minus_all_tied':(0,1),
                      'all_tens_minus_all_nines':(0,1,2),'leader_minus_all_eligible':(0,1,2)}
        for name,need in requirements.items():
            expected=all(mask[j] for j in need)
            assert g[name]['status']==('measured' if expected else 'unresolved')
            assert (g[name]['difference_pp'] is None)==(not expected)
        masks+=1
    assert masks==128
    leader=[]
    for amount in ['999999.99','1000000','1000000.01']:
        perturbed=r6.freeze(plan.at,r6.update(rows,1,turnover=Decimal(amount)))
        g=r6.evaluate(perturbed,plan.at+r6.LAG,bids)['groups'][0]
        leader.append(g['qualifiers'][0])
        assert Decimal(g['top_score_mean_pct'])==Decimal('0.299')
    assert leader==['A','A','B']
    print('Validated',shuffled,'input orders and',masks,'missing-bid masks. Turnover grid winners',leader)

if __name__=='__main__':run()
