"""Original agree.py compared the simple rate with the corrected rate.
This second pass compares like with like. Compare independent aggregates. Read only reduced public evidence."""
from pathlib import Path
import hashlib,json,sys
HERE=Path(__file__).resolve().parent
FILES={'Measured.json':'ff4cf7905e1216858f4b388d5faece8eac4f7ffdfc02b2c1969f4d22ff157522','Continuity.json':'e201eb427bc7f33dfb3bfdba2019f84989028eef792aedc6d87f4a3db355f214',
'../teams/pump_check/Audit.json':'36bfa0135941ae1c11f87ad379655b8d116de329fcd013b754bd9e27554cd31b',
'../teams/pump_check/Follow-up.json':'5d5fcbfe8b93be4b7c85f9ddbd43f712471feeac75cd92126063b9cccfe0a5ed',
'../teams/pump_fees/Challenge.json':'626a3703ffe29d58bfef2aad9f29ac62ce5d21f5235d15c8ce961cad126327d0',
'../teams/pump_fees/Arithmetic.json':'6b70ae665d73d6436a2064b974d834478b3104d73d4c7c3010db62305021e7a9'}
def sha(b):return hashlib.sha256(b).hexdigest()
def read(path):
    p=(HERE/path).resolve()
    assert p.is_relative_to(HERE.parent)
    b=p.read_bytes()
    assert sha(b)==FILES[path],path
    v=json.loads(b)
    return v.get('sealed',v)
def match():
    original,step,other,detail,fees,components=map(read,FILES)
    report=original['counts'];o=original['coverage'];q=other['coverage']['counts']
    assert o['attempts']==q['slice_rows'] and o['matched']==q['slice_detail_pairs']==q['slice_landed']
    assert o['projected_t']==q['trade_projection'] and o['earlier_t']==q['trade_earlier']
    assert o['projected_d']==q['detail_projection'] and o['earlier_d']==q['detail_earlier']+q['detail_without_projected_trade']
    assert all(o[k]==detail['counts'][k]for k in ['pumpswap_landed','pumpswap_failed','curve_landed','curve_failed'])
    assert other['pools']['eligible_pools']==report['distinct']['pools']
    assert other['pools']['eligible_mints']==report['distinct']['coins']
    assert other['pools']['one_observation']==report['distinct']['pools_single']
    assert other['pools']['most_observations']==report['distinct']['busiest_rows']
    for name,v in report['network'].items():
        w=other['transactions'][name]
        assert w['transactions']==v['transactions'] and w['rows']==v['legs']
        assert w['multirow_transactions']==v['multiple']
        assert w['network_once']==v['network'] and w['network_repeated_by_row']==v['sum_by_row']
        assert w['tips_once_known']==v.get('tip',0)
    for g,label in [('exact_out','output'),('exact_in','input'),('sale','sale')]:
        x=report['by_instruction'][g];a=detail['per_category'][label];b=fees['actual'][g]
        assert x['rows']==a['events']==b['rows']
        assert x['fees']==a['venue_cost_sum']
        assert x['rounded_fee_mismatch']==a.get('any_stated_rate_mismatch',0)==components['totals'][g]['components_differ']
        assert x['curve_other']==0
        assert a.get('any_alternative_rate_mismatch',0)==b.get('unexplained_creator_only',0)==b['nominal_failure']
        assert x['off_by_one']==a.get('one_lamport_residual',0)==b.get('user_spend_residual',0)
    k=detail['balances']['all']
    assert k['events']==report['steps']['comparisons']
    assert k['any_component_exception']==report['steps']['gap']
    assert k['offsetting_quote_components']==step['modes']['shuffled']
    assert k['base_and_effective_exception']==step['modes']['tokens']
    assert sum(fees['overlap'].values())==report['filters']['kept']
    assert fees['overlap']['none']==sum(z['strict_without_multi_or_zero']for z in fees['actual'].values())
    return dict(method=sha(Path(__file__).read_bytes()),sources=FILES,events=o['attempts'],transaction_count=sum(r['transactions']for r in report['network'].values()),
             pools=report['distinct']['pools'],eligible=report['filters']['kept'],subsets=fees['overlap'],formula_errors=fees['overlap']['formula'],effective_gaps=k['base_or_effective_exception'])
if __name__=='__main__':
    if not __debug__:raise ValueError()
    out=match()
    fn=HERE/'Reviewed.json'
    data=(json.dumps(out,sort_keys=True,indent=2)+'\n').encode()
    if sys.argv[1:]==['record']and not fn.exists():
        with fn.open('xb')as h:h.write(data)
    assert fn.read_bytes()==data
    print(sha(data),out['events'],out['subsets'])
