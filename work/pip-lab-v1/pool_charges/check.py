"""Compare arithmetic and old-event aggregates against separate implementations."""
from pathlib import Path
from hashlib import sha256
import json

HERE=Path(__file__).resolve().parent
PINS={
 'Theory.json':'de636b6e3e3dc8652575ee3e5a1a6a9027c1806662a4fe06a95b15d79e936872',
 'OldRates.json':'76cb01878ce53e8d6ea08ebf2bcd53e13177ddda12540289c9f08d421547b213',
 '../teams/pool_fee_bound/Fixture.json':'abade88df30ae7208d7b9b02180aaf23c241a3a480f6ac4bc5faf09330d38e2c',
 '../teams/pool_fee_bound/Checks.json':'c0993ceb68801eca90a3ac32cc18e8fd393178c14fc9a3c15be2ff1b5bd577ba',
 '../teams/pool_rate_history/Historical.json':'cb8effa68e3c71eaf782b40641c1134b9c7c20f87b0a90f3b4d466ef4f1af877'
}

def sha(p):
    return sha256(p.read_bytes()).hexdigest()

def check():
    assert __debug__
    for file,h in PINS.items():
        assert sha(HERE/file)==h
    t,o,e,r,w=(json.loads((HERE/file).read_bytes()) for file in PINS)
    assert sha(HERE/'Plan.md')==t['plan']==o['study']==w['pins']['pool_charges/Plan.md']
    assert sha(HERE/'theory.py')==t['source'] and sha(HERE/'october.py')==o['script']
    assert sha(HERE.parent/'fee_model'/'Cases.json')==t['prior']
    assert sha(HERE.parents[2]/'outputs'/'Pip-Day'/'Costs.html')==t['calculator']
    assert json.dumps(t['rows'],sort_keys=True)==json.dumps(e,sort_keys=True)
    assert len(e)==r['cases']['rows']==512 and set(t['ranges'])==set(r['frontier'])
    assert sum(v['pairs'] for v in t['ranges'].values())==r['rate_cells']==73728
    for k,v in r['frontier'].items():
        ref=t['ranges'][k]
        p,side=k.split('_')
        assert v['best']==e[f'{p}_21000_30_30_{side}']
        assert v['worst']==e[f'{p}_21000_125_125_{side}']
        assert v['best']['net']==ref['high_net'] and v['worst']['net']==ref['low_net']
        assert v['best']['minbp']==ref['minimum_rise_bp'] and v['worst']['minbp']==ref['maximum_rise_bp']
        assert v['net_at_25']==e[f'{p}_21000_25_25_{side}']['net']
        assert v['positive']==ref['positive']==0 and not v['ties']
    assert o['matched']==w['coverage']['matched']
    tags={'multi':'multi_hop','none':'narrow','remainder':'residual','zero':'zero_gross','formula':'payment_or_gross'}
    assert {tags[tag]:n for tag,n in o['tags'].items()}==w['disjoint_partition']
    for pop,y in w['populations'].items():
        x=o['groups'][pop]
        assert x['n']==y['rows']==y['rated'] and x['minimum']==y['minimum'] and x['maximum']==y['maximum']
        assert x['distinct']==y['distinct_totals'] and x['rate_counts']==y['totals']
        assert [y['bands'][k]for k in ('below_25','25_to_29','30_to_125','above_125')]==x['bands']
        assert x['missing']==y['bands']['invalid']+y['bands']['missing']
        assert x['creator_zero_positive']==y['creator'].get('zero_paid_positive_gross',0)
    assert w['creator_exceptions']['all_zero_paid_with_positive_rate']==o['groups']['broad']['creator_zero']
    assert w['creator_exceptions']['incompatible_with_all_bases']==o['groups']['broad']['creator_zero_positive']
    record=dict(inputs=PINS,checker=sha(Path(__file__)),friction_rows=len(e),rate_cells=r['rate_cells'],
        events=w['populations']['broad']['rows'],accepted=w['populations']['narrow']['rows'],
        rates=sum(x['distinct'] for x in o['groups'].values()),checked=True)
    return record

if __name__=='__main__':
    data=check()
    raw=(json.dumps(data,indent=2,sort_keys=True)+'\n').encode()
    out=HERE/'Checked.json'
    if not out.exists():
        with out.open('xb') as f:f.write(raw)
    assert raw==out.read_bytes()
    print(sha(out),data['friction_rows'],data['rate_cells'],data['events'],data['rates'])
