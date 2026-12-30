"""Compare event counts from two parsers of the same selected fields."""
from pathlib import Path
import json
from hashlib import sha256
from collections import Counter
HERE=Path(__file__).resolve().parent
INPUTS={'Counts.json':'4caaebe26f4b7a63fa4c6efa677a8938a00454bae9c70f683268a798d0bbd0d0',
'Controls.json':'fd8a10c176de0d26a3bd3b85ed67ae5c4e6466f3e02c9f33c4a79c2c96903113',
'../teams/zero_pair_review/Counts.json':'055300d7838981945f74037ced9f509af8db4e6de7b06fb09d965aa1621194c0',
'../pool_charges/OldRates.json':'76cb01878ce53e8d6ea08ebf2bcd53e13177ddda12540289c9f08d421547b213',
'../pool_charges/Checked.json':'c9b9ba862d347d497b052bc4a71ec07ffaac33c5d44e057c22cea811770bc583'}

def sha(p):return sha256(p.read_bytes()).hexdigest()
def verified():
    assert __debug__
    for k,v in INPUTS.items():assert sha(HERE/k)==v
    z,c,other,base,q=[json.loads((HERE/k).read_bytes())for k in INPUTS]
    assert q['checked'] and q['inputs']['OldRates.json']==z['data']
    assert other['freeze']=='b2c669ade4e3fd00404fff35f9a016f6b08a6b13c9a45003cb0014fbce8922f0'
    assert other['coverage']['matched']==base['matched']
    for k,h in c['files'].items():
        assert sha(HERE/k)==h
    assert c['files']['Plan.md']==z['plan'] and c['files']['check_pairs.py']==z['script']
    assert sha(HERE.parent/'pool_charges'/'october.py')==z['reader']
    x=other['summary']
    assert x['broad']==z['broad'] and x['checks']==base['tags'] and x['checks']['none']==z['eligible']
    r=z['summary']
    for k,t in r['sizes'].items():
        v=x['zeros']['all' if k=='total' else k]
        assert t['n']==v['rows']==v['gross_positive']
        assert t['bands']==[v['gross_bins'][j]for j in ['below_1000','1000_to_99999','100000_to_3999999','4000000_or_more']]
        assert t['minimum']==v['minimum']and t['maximum']==v['maximum']and t['median']==v['lower_median']
    b=x['zeros']['all']
    assert b['rows']==base['groups']['narrow']['rate_counts']['0']==r['fees']['zero']
    assert r['fees']['total_lamports']==b['reported_fee_lamports']==0 and b['reported_fee_positive']==0
    assert r['slots']==b['slots']and r['txs']==b['transactions']and r['method']==b['instructions']
    assert r['side']==b['side'] and all(b[k]==n for k,n in r['flags'].items())
    names=dict(all='any_zero',buy='buy',sell='sell',both='both',ordered='later_transaction_and_timestamp',with_nonzero='also_nonzero')
    assert r['pools']=={k:x['pools'][v]for k,v in names.items()}
    first=x['first_buy']
    assert Counter(r['first'])==Counter(first['predecessor'])
    assert Counter(r['prior'])==Counter(x['predecessors']['all'])
    y=r['follow']
    assert y['missing']==first['windows']['missing']and y['outside']==first['windows']['outside']
    assert y['seen']==first['windows']['observed']
    assert y['both_usable_zero']==first['two_usable_zero'] and y['both_usable_zero_sell']==first['two_usable_zero_ending_sale']
    views=Counter()
    joined=0
    for k,n in first['selected']['issues'].items():
        start,status,predecessor,rate,side=k.split('/')
        key='|'.join((predecessor,'eligible'if status=='none'else'exception',rate,side))
        views[key]+=n
        joined+=n*(start=='usable')
    assert views==r['later'] and sum(views.values())==y['seen']
    assert joined==0 and first['alignment']['usable/missing']==r['first']['usable']==1
    return dict(inputs=INPUTS,method=sha(Path(__file__)),events=b['rows'],pools=first['total'],follow=y,
                first_usable_missing=1,matched=True,exceptions=base['tags']['formula'])

if __name__=='__main__':
    results=verified()
    f=HERE/'Checked.json'
    raw=(json.dumps(results,sort_keys=True,indent=2)+'\n').encode()
    if not f.exists():
        with f.open('xb') as g:
            g.write(raw)
    assert f.read_bytes()==raw
    print(sha(f),results['events'],results['pools'],results['follow'])
