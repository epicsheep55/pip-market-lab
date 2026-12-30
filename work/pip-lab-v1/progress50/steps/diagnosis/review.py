"""Offline recheck of a dated price rejection audit, never suitable for posting trades."""
from pathlib import Path
import sys,json,runpy,hashlib
from decimal import Decimal as D
from collections import Counter
F=Path(__file__).resolve().parent
T=F.parents[1]/'execution/round26'
def blob(p):
    assert p.resolve()==p and p.is_file()
    return p.read_bytes()
def sha(p):return hashlib.sha256(blob(p)).hexdigest()
def read(p):return json.loads(blob(p))
def synthetic():
    a=runpy.run_path(str(F/'observe.py'))
    assert a['inputs']()==a['PINS']
    c=dict(macro_at=999.,btc_change_pct=0,sol_change_pct=0,volatility_pct=11,
            migration_verified=True,quote_full=True,quote_status='verified',pair=1,mint=2,
            quote_pool=1,quote_mint_in_scope=2,quote_at=984.,exit_quote_at=994.,entry_quote_raw=500000,
            tokens_quote_raw=1234,impact_pct=.4,return_quote_raw=515000)
    tests=[({},'approved'),({'return_quote_raw':514999},'cost'),({'return_quote_raw':500000},'cost'),
           ({'impact_pct':1.001},'route_impact'),({'macro_at':399},'macro_missing'),
           ({'volatility_pct':20},'market'),({'btc_change_pct':-6},'market'),({'sol_change_pct':-10},'market'),
           ({'exit_quote_at':997},'route_other'),({'quote_at':939},'route_expired'),
           ({'quote_status':'Quote deferred · required Sniper chart check failed'},'route_chart'),
           ({'quote_status':'entry unsupported SOL bridge'},'route_bridge'),
           ({'quote_status':'exit no public Jupiter quote (HTTP 400)'},'route_no_quote'),
           ({'quote_status':'Quote skipped · no verified recent independent sale'},'route_no_sale'),
           ({'quote_status':'Quote skipped after a failed safety check'},'route_safety')]
    for update,expected in tests:
        assert a['infer'](dict(c,**update),1000,True,500000,20000)==expected
    for fee,expected in ((12500,'approved'),(12501,'cost')):
        assert a['infer'](dict(c,return_quote_raw=500000),1000,True,500000,fee)==expected
    assert a['infer'](c,1000,False,500000,20000)=='migration'
    print('classification checks',len(tests)+3)
def crosscheck():
    a=read(F/'Attempt.json')
    assert a['reader']==sha(F/'observe.py')
    assert a['inputs'][0]==sha(F/'Plan.md')
    b=read(F/'Counts.json')
    assert b['attempt']==sha(F/'Attempt.json')and b['disarmed_checks']==2 and not b['permission']
    assert b['coverage'] and b['votes_unchanged']and not b['forward_trades']
    x=runpy.run_path(str(T/'diagnose.py'))['evaluate'](blob(F/'Rows.json'))
    assert x['rows_sha256']==b['rows']==sha(F/'Rows.json')
    assert x['coverage']['ok']and x['forward_trades']==0 and not x['approval_granted']
    assert b['market']==x['market_before_votes']['rows']
    for z,y in [(b['all'],x['all_rows']),(b['guard'],x['market_migration_rug'])]:
        assert y['rows']==z['total']and y['category_matches']==z['match']
        assert y['counts']['macro_reason']==z['macro_reasons']and y['counts']['quote_reason']==z['quote_reasons']
        assert y['usable']==z['usable']
        assert y['threshold_missed']+y['threshold_met']==y['usable']
    return dict(counts=sha(F/'Counts.json'),rows=sha(F/'Rows.json'),second=sha(T/'diagnose.py'),
                reader=sha(Path(__file__).resolve()),observations=b['all']['total'],guarded=b['guard']['total'],
                matches=b['guard']['match'],verified_new_trades=0,execution_permitted=False)
if __name__=='__main__':
    assert sys.flags.no_site and sys.flags.isolated and sys.version_info[:2]==(3,12)and __debug__
    assert sys.argv[1:] in (['test'],['save'],['verify'])
    synthetic()
    if sys.argv[1]!='test':
        result=crosscheck()
        target=F/'Agreement.json'
        raw=(json.dumps(result,sort_keys=True,indent=2)+'\n').encode()
        if sys.argv[1]=='save':
            with target.open('xb')as out:out.write(raw)
        assert blob(target)==raw
        print(result['observations'],result['guarded'],result['matches'],sha(target))
