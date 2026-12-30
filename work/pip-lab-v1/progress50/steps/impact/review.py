"""Compare the two anonymous readings from the impact study without reading the scanner again."""
from pathlib import Path
from collections import Counter
from datetime import datetime
from hashlib import sha256
import runpy,json,sys
F=Path(__file__).resolve().parent
T=F.parents[1]/'execution/round28'
def blob(p):
    assert p.is_file()and p.resolve()==p
    return p.read_bytes()
def load(p):return json.loads(blob(p))
def h(p):return sha256(blob(p)).hexdigest()
def compare():
    a=load(F/'Attempt.json')
    assert a['plan']==h(F/'Plan.md')and a['reader']==h(F.parent/'diagnosis/observe.py')and a['program']==h(F/'record.py')
    end=datetime.fromisoformat('2026-12-29T22:52:00+00:00').timestamp()
    assert end+30<=a['start']<end+600
    first=load(F/'Counts.json')
    assert first['public_only']and first['disarmed_checks']==2 and not first['permission']and first['forward_trades']==0
    assert first['attempt']==h(F/'Attempt.json')and first['rows']==h(F/'Rows.json')
    original=runpy.run_path(str(F/'record.py'))
    original['test']()
    second=runpy.run_path(str(T/'impact.py'))['evaluate'](blob(F/'Rows.json'))
    # JSON object keys are strings. Normalize only size keys after checking for collisions.
    for cohort in ('all','guard','guard50'):
        sizes=second[cohort]['sizes']
        assert all(type(amount)is int and amount>0 for amount in sizes)
        second[cohort]['sizes']={str(amount):count for amount,count in sizes.items()}
    assert second==load(T/'Result.json')
    assert second['rows_sha256']==first['rows'] and second['coverage']['ok']and not second['forward_trades']and not second['approval_granted']
    rows=load(F/'Rows.json')
    eligible=[r for r in rows if original['d'].verified(r)and r['migration']and r['rug']]
    result={}
    mapping=dict(reviews='rows',pools='distinct_markets',pool_sizes='market_sizes',quote='quote_reasons',
                 reason='macro_reasons',impact='impact_kind',bands='band',sides='side',base='pool_base',exit_skipped='exit_skipped',
                 usable='usable',size='sizes')
    for key,group in (('all',rows),('guard',eligible),('guard50',[r for r in eligible if r['principal']==500000])):
        x,y=first[key],second[key]
        assert x==original['summary'](group)and y['inferred_differences']==0
        for left,right in mapping.items():
            assert x[left]==y[right],(key,left,right)
        z=y['within_group']
        assert x['repeats']==z['later']['rows']
        assert x['compound']==y['category'].get('mixed_route_impact',0)
        assert x['later_usable']==z['keys_first_price_later']==0 and x['later_macro']==z['keys_first_macro_yes_later']==0
        assert y['macro_yes']==y['usable']==0
        assert x['changed']==z['changed_later_rows']
        result[key]=dict(rows=x['reviews'],pools=x['pools'],first_by_size=x['pool_sizes'],repeated_checks=x['repeats'],
                         changes_from_first=x['changed'],types=y['category'],standalone_buys_hidden=z['later']['category'].get('above_buy',0),
                         hidden_by_filtering_later=y['keys_hidden_by_filtering_later'],usable=y['usable'])
    return dict(cohorts=result,counts=h(F/'Counts.json'),observation=h(F/'Rows.json'),independent=h(T/'Result.json'),
                method=h(T/'impact.py'),comparison=h(Path(__file__).resolve()),verified_new_trades=0,execution_permitted=False)
if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12)and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert sys.argv[1:]in (['save'],['verify'])
    output=compare()
    b=(json.dumps(output,indent=2,sort_keys=True)+'\n').encode()
    path=F/'Agreement.json'
    if sys.argv[1]=='save':
        with path.open('xb')as f:f.write(b)
    assert blob(path)==b
    print(output['cohorts'],sha256(b).hexdigest())
