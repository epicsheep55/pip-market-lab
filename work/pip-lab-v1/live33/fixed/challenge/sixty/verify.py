"""Fail closed on reader or evidence drift. Supervisor uses Python 3.12 -I -S."""
from hashlib import sha256
import ast
import json
from pathlib import Path
import runpy
import sys

HERE=Path(__file__).resolve().parent
FIXED=HERE.parents[1]
READER=FIXED/'operator/sixty'
PINS={
    'Plan.md':'700a0261ac6c516826917e4ec9912fde5ebf4cf38f2dc62c1b8ac7344c960860',
    'reader.py':'60ab48a57bcfef66a9cc5b13093f19a36caaff8b5af3998082364a6d8bd0c1ae',
    'Sources.json':'b218a5faa3f500e153a1b2bdd7c26773b98c68b287fb27d51c4305f23a3d6917',
}
PRIOR='52d5eafab34c5a48e362acb6cf7580cb618cebb5243cc422f98fab2ec2ff9132'
FILES=('Owners.json','Review.md','verify.py','actual.py','actual_last.py',
       'reference/reader.py','reference/Reader.md','critic/reader.py','critic/Reader.md')

def digest(path):return sha256(path.read_bytes()).hexdigest()
def get(name):return runpy.run_path(str(HERE/name))

def pins():
    assert PINS=={k:digest(READER/k) for k in PINS}
    dependencies=json.loads((READER/'Sources.json').read_bytes())
    tree=ast.parse((READER/'reader.py').read_bytes())
    sources=ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign)
                                 and getattr(n.targets[0],'id',None)=='SOURCES'))
    assert len(dependencies)==8 and dependencies=={k:digest(FIXED/path) for k,path in sources.items()}
    assert digest(FIXED/'operator/trial03.json')=='0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6'
    assert digest(HERE/'Baseline.json')==PRIOR
    prior=json.loads((HERE/'Baseline.json').read_bytes())
    assert prior['artifacts']=={k:digest(HERE/k) for k in prior['artifacts']}
    return dict(new={k:digest(HERE/k) for k in FILES},sources=dependencies,inputs=PINS,original=PRIOR)

def replay():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)):
        raise RuntimeError('use isolated Python 3.12 -I -S with assertions enabled')
    hashes=pins()
    owners=json.loads((HERE/'Owners.json').read_bytes())
    assert [(o['id'],o['reader']) for o in owners]==[
           ('challenge','actual.py'),('reference','reference/reader.py'),('critic','critic/reader.py')]
    earlier=json.loads((HERE/'Baseline.json').read_bytes())
    assert get('baseline.py')['verify']()==PRIOR
    account=get('reference/reader.py')['verify']()
    transport=get('critic/reader.py')['verify']()
    assert account['reader']==transport['reader']==PINS['reader.py']
    assert transport['route']==hashes['sources']['route']
    assert transport['external_requests']==account['external_requests']==0
    assert account['native_raw']==earlier['reference']['native_raw']==int(transport['simulated_debits'][0])==600000
    assert account['comparison_raw']==earlier['reference']['comparison_raw']==750000
    assert transport['reported_bps_refusals']==12 and transport['wrong_sizes_or_methods']==5
    assert account['drift_rejected']==8 and account['equal_clones_refused_by_wire']==2
    child=get('actual.py')['run_child']
    clocks=child('actual')
    pressure=child('pressure')
    assert clocks.keys()==earlier['before'].keys() and len(clocks)==21
    assert earlier['before']['global_monotonic']['open_at_boundary'] and not clocks['global_monotonic']['open_at_boundary']
    now_held=['duplicate','bad_header','oversize','malformed','too_early_ns','too_early_us']
    for mode in now_held:
        assert earlier['before'][mode]['results'][-1]==200 and clocks[mode]['results'][-1]=='blocked'
        assert clocks[mode]['mock_contacts']+1==earlier['before'][mode]['mock_contacts']
    assert earlier['pressure']['slow']['mock_start_ns']==20_000_000_000
    assert earlier['pressure']['stop']['stop_at_mock_start']
    assert pressure['cases']['normal']['send_ns']==19_999_999_000
    assert all(v['stopped'] and v['mock_reads']==0 for k,v in pressure['cases'].items() if k!='normal')
    assert len(pressure['cases'])==12 and pressure['external_requests']==0
    assert hashes==pins()
    return dict(hashes=hashes,account=account,transport=transport,clock_cases=clocks,final_gate=pressure,
                prior_continuations_held=now_held,launcher_tested=False,external_requests=0)

def verify():
    data=(json.dumps(replay(),sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')
    assert data==(HERE/'Receipt.json').read_bytes()
    return dict(sha256=sha256(data).hexdigest(),reader=PINS['reader.py'],external_requests=0,
                clock_traces=21,final_gate_changes_held=11,launcher_tested=False)

if __name__=='__main__':print(json.dumps(verify(),sort_keys=True))
