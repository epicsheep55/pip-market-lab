"""Post-score integrity and arithmetic checks of saved simulated aggregates only."""
from pathlib import Path
import sys
import json
from collections import Counter

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from independent import digest, fixed, inventory, BALANCE, PRINCIPAL


def audit(label):
    archive = json.loads((HERE/(label+'.json')).read_bytes())
    assert archive['before']==digest(HERE/'Before.json')
    result = archive['data']
    assert result['window']==label
    assert sum(result['counts']['tags'].values())==result['filters']['kept']
    assert not any(r['fit'] for r in result['admission'])
    counters = Counter()
    for row in result['portfolios']:
        slots = row['slots']
        assert len(slots)==3
        assert row['purchases']==3
        assert row['purchases']==row['sold']+row['open']
        assert row['cash']==BALANCE-row['paid']+row['received']
        assert row['cash']==BALANCE+row['closed_change']-row['open_debits']
        assert row['terminal']==(None if row['open'] else row['cash'])
        assert row['paid']==sum(leg['basis'] for leg in slots)
        assert row['received']==sum(leg.get('received',0) for leg in slots)
        assert row['locked']==sum(leg['locked'] for leg in slots)
        assert row['economic_closed']==sum(leg['after']+leg['locked'] for leg in slots if 'after' in leg)
        for item in slots:
            assert item['basis']>=PRINCIPAL+item['locked']
            assert 2*item['basis']-PRINCIPAL-item['locked']<=800_000
            if item['outcome']=='sold':
                assert item['after']==item['received']-item['basis']
                assert item['received']==item['gross_usd']-item['exit_fee']
            else:
                assert 'received' not in item and 'after' not in item
            if item['request'] is not None:
                assert item['deadline']==item['request']+2 and 1<=item['request']<=13
            elif item['outcome']!='missing_check':
                assert item['deadline']==15
            if item['trigger']=='gain':
                assert row['policy']=='separate'
            counters[item['outcome']]+=1
        counters['portfolios']+=1
    for pair in result['pairs']:
        selection = {p['policy']:p for p in result['portfolios'] if all(
            p[key]==pair[key] for key in ['cut','setup','coverage'])}
        assert set(selection)=={'clock','separate'}
        if pair['complete']:
            assert all(r['sold']==3 for r in selection.values())
            assert pair['difference']==selection['separate']['cash']-selection['clock']['cash']
            counters['paired']+=1
        else:
            assert pair['difference'] is None and pair['without_best'] is None
            counters['unresolved_pair']+=1
    return dict(counters)


if __name__=='__main__':
    assert inventory()==json.loads((HERE/'Before.json').read_bytes())['sources']
    factors = {k: digest(HERE/k) for k in ['checks.py','Before.json','opening.json','late.json']}
    fixed('After.json',dict(digests=factors,checks={name:audit(name) for name in ['opening','late']}))
    print('Both simulations verified')
