"""Offline reproducibility and regression checks, including preserved earlier failures."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE=Path(__file__).resolve().parent
PINS={
    "roles.py":"8e3e26ff473e9b6b2650a1de805881841dbd1582c4ca37879d94e661dcca6682",
    "earlier-roles.py.txt":"6748c04ee64ae682428f5f2b82702ed812b529848b58cf2dc93ee5dae562c4db",
    "first-bps.py.txt":"07344a68b2df255aa90425dc2f177da5efe672bc32516c4b75e4b52e088b947e",
    "examples.py":"aaa66b2edb9424903a574871dfb4a307a1fce672ff89c77a6573769ad9bb5107",
    "summarize.py":"d4bc7625a6471d2e20f6b504abb3bd23f301383595a7e326f5fce6550f5ffdea",
    "stop_gap/projection.py":"0545913dbe79fb68894b8e2cb2e14bab7d0d4b130c4b7744a2763ea34f00a748",
    "Summary.json":"5a3bf5c31845a235f2fb96411bcb05897ca9848cb0635942cd86c3863a418493",
    "../../live33/fixed/operator/sixty/v4.py":"c649862aeb6ae6d13737f9af40f22fbd14a40ae953da05776a1c734758d9387f",
    "../../live33/fixed/routing/sixty/dispatcher.py":"8b141236ab377837b889ec6fa33dc4e2fa0769598ba6f10b3bef63ec1fd1b83d"
}


def get(name):
    return runpy.run_path(str(HERE/name))


def prior_fault(api,fixture):
    original=fixture(api)
    states=[]
    for side,bps,nominal in [('entry',73,999899), ('sale',73,614486), ('sale',0,610000)]:
        leg=getattr(original,side)._replace(reported_bps=bps,nominal_raw=nominal)
        changed=original._replace(**{side:leg})
        outcome=api['assess'](changed)
        assert not outcome['approval'] and not outcome['live_authority']
        states.append(outcome['intersection'])
    return states


def check():
    if not __debug__:
        raise RuntimeError('Assertions required')
    for name,pin in PINS.items():
        assert sha256((HERE/name).read_bytes()).hexdigest()==pin,name
    assert get("stop_gap/test.py")['test']() is True
    owners=json.loads((HERE/'Owners.json').read_bytes())
    assert {o['id'] for o in owners}=={'execution','stop_gap','critic'} and len(owners)==3
    assert all((HERE/o['file']).is_file() for o in owners)
    api=get('roles.py')
    fixture=get('examples.py')['fixture']
    assert prior_fault(get('first-bps.py.txt'),fixture)==['supported']*3
    assert prior_fault(api,fixture)==['held']*3
    result=get('summarize.py')['result']()
    assert result==json.loads((HERE/'Summary.json').read_bytes())
    assert not result['approval'] and not result['live_authority']
    assert all(c['baseline']==c['intersection']=='held' and not c['synthetic'] for c in result['cases'])
    states=lambda x: tuple(x[k] for k in ('coverage','unwind','risk'))
    assert list(map(states,result['cases']))==[('supported','held','unknown'),
                                              ('held','unknown','unknown'),
                                              ('held','unknown','unknown')]
    assert all(x['synthetic'] and not x['observed_credit'] and not x['approval'] for x in result['examples'])
    for x in result['examples'][1:]:
        assert x['intersection'] in ("held","unknown")
    assert set(map(states,result['examples'])) >= {
        ('held','supported','supported'), ('supported','held','supported'), ('supported','supported','held')}
    assert result['coverage']['previous_holds_preserved']==36
    critic=get('critic/check.py')['check'](api,fixture)
    assert critic['rows']==result['day']['reviews']==5073
    assert critic['ineligible_for_upgrade']==result['day']['prior_nonapprovals']==5062
    assert critic['possible_intersection']==result['day']['possible_retained_bounds']==[0,11]
    assert critic['synthetic_snapshots']=={'held':46,'supported':1,'unknown':19}
    # Original approval alone can never repair a missing or invalid sibling result.
    base=fixture(api)
    rejected=0
    for invalid in [True,False,0,-1,1.0,'600000',2**64]:
        for side in ('entry','sale'):
            for field in ('request_raw','input_raw','nominal_raw','minimum_raw','requested_bps','reported_bps'):
                altered=getattr(base,side)._replace(**{field:invalid})
                changed=base._replace(**{side:altered})
                assert api['assess'](changed)['intersection']!='supported'
                rejected+=1
    for x in ['NaN','-Infinity','1e-3','-1.0000000000000001','1.0000000000000001',True,None]:
        for side in ('entry','sale'):
            changed=base._replace(**{side:getattr(base,side)._replace(impact_pct=x)})
            assert api['assess'](changed)['intersection']!='supported'
            rejected+=1
    return dict(archived_holds=36, old_rate_discrepancies=3, corrected=3,
                extra_malformed_or_boundary_cases=rejected, independent=critic, new_approvals=0)


if __name__=='__main__':
    def offline(event, args):
        if event.startswith(('socket.', 'subprocess.', 'urllib.')) or event=='os.system':
            raise RuntimeError('offline only')
    sys.addaudithook(offline)
    print(json.dumps(check(),sort_keys=True))
