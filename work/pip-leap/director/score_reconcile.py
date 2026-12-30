"""Coverage-only output while reconciling explicitly released Depth scores.
All comparisons use original atom sizes or independently verified spot quantities.
"""
from depth_bounds import Interior,pair,positive,P,DEN,Q
from depth_contract import bind,TOKENS
from fractions import Fraction as F
from hashlib import sha256
from itertools import product
from collections import Counter
import json


def audit(score_raw,receipt,authorized,index):
    assert type(index)is int and 1<=index<=9
    assert sha256(score_raw).hexdigest()==receipt
    score=json.loads(score_raw.decode('utf-8-sig'))
    data,hashes=bind(authorized)
    left,right=f'{index}a',f'{index}b'
    assert score['index']==index
    assert score['receipts']=={k:hashes[k]for k in {'1a',left,right}}
    a,b=data[left],data[right]
    if a['clock']and b['clock']:
        assert score['elapsed']==b['clock']-a['clock']
    roles=set()
    totals=Counter()
    for row in score['readings']:
        tok,style=row['asset'],row['style']
        assert (tok,style) not in roles
        roles.add((tok,style))
        via=style=='bridge'
        planned=[('WSOL-USDC','USDC','WSOL'),(tok+'-WSOL','WSOL',tok)] if via else [
            (tok+'-USDC','USDC',tok)]
        fixtures=pair(a,b,tok,via)
        for title,expected in [('buy','buy'),('immediate','same'),('delayed','later')]:
            stage=row[title]
            price=fixtures[expected]
            assert stage['available']is (price is not None)
            totals['phase_states']+=1
            if price is None:
                assert stage.get('atoms')is None
                continue
            assert positive(stage['atoms']) and stage['atoms']==price
            totals['atom_outputs']+=1
            state=b if title=='delayed' else a
            path=planned if title=='buy' else [(k,y,x)for k,x,y in reversed(planned)]
            q=P if title=='buy'else fixtures['buy']
            assert len(path)==len(stage['legs'])
            for (pool,x,y),leg in zip(path,stage['legs']):
                c=Interior.from_pool(state['pools'][pool],x,y)
                assert (leg['pool'],leg['src'],leg['dst'])==(pool,x,y)
                assert leg['gross']==q
                z=q*(DEN-c.fee)//DEN
                assert leg['net']==z
                if c.zero_in:
                    end=-((-c.L*Q*c.p)//(c.L*Q+z*c.p))
                else:
                    end=c.p+z*Q//c.L
                assert end==leg['sqrt_end']
                q=c.exact(q)
                assert q==leg['received']
                totals['positive_legs']+=1
            assert q==stage['atoms']
    assert roles==set(product(TOKENS,('direct','bridge')))
    return dict(index=index,elapsed=score.get('elapsed'),source=receipt,inputs=score['receipts'],
                scope='Supported outputs and leg identities compared. No performance interpretation.',checks=dict(totals))
