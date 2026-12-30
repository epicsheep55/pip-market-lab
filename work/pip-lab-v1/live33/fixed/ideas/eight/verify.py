"""Read-only sizing verification, without any votes, service or app."""
from pathlib import Path
from runpy import run_path
from hashlib import sha256
import json
import sys

HERE=Path(__file__).resolve().parent


def digest(name):
    return sha256((HERE/name).read_bytes()).hexdigest()


def read(name):
    return json.loads((HERE/name).read_bytes())


def call(script,fn,file=None):
    value=run_path(str(HERE/script))[fn]()
    if file:
        assert value==read(file),file
    return value


def verify():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
            and sys.dont_write_bytecode and sys.flags.no_site):
        raise SystemExit('Use Python 3.12 -B -I -S')
    assert digest('Sources.json')=='f75d5dbeea6e0d7d108b09cc8f949c5ccd3fd7e1806f0d45e71673f30d9777ac'
    pins=read('Sources.json')
    for name,pin in pins.items():
        assert digest(name)==pin,name
    owners=read('Owners.json')
    assert [o['id'] for o in owners]==['ideas','residual','critic']
    assert all(set(o)=={'id','task','file'} and o['task'] and o['file'] in pins for o in owners)
    inputs=read('../../../operator/trial02.json')
    for path in ('residual/Profile.json','residual/Edge.json'):
        for name,pin in read(path)['staged_sha256'].items():
            assert digest('../../../operator/trial02/'+name)==inputs[name]==pin,name
    assert digest('../../costs/next/row.py')==read('../../costs/next/Release.json')['files']['row.py']
    before=set(sys.modules)
    profile=call('residual/profile.py','check','residual/Profile.json')
    edge=call('residual/edge.py','check','residual/Edge.json')
    report=call('lead/compare.py','generate','lead/Result.json')
    oracle=call('critic/oracle.py','verify','critic/Checked.json')
    limit=call('critic/deposit.py','verify')
    assert not any(n.startswith(('live.','data.')) or n in (
        'agents.risk','core.voting_engine','core.portfolio','agents.registry')
        for n in set(sys.modules)-before)
    assert edge['minimum_mathematical_raw']==402011
    assert limit['maximum_deposit_lamports']==283333 and limit['next_lamport_headroom_nano_usd']<0
    assert len(profile['rejected_metadata'])==13
    for name,(depth,b,f,ref) in zip(('base','middle','upper'),profile['plans'],strict=True):
        case=report['cases'][name]
        plans=case['plans']
        assert case['features']['liquidity_usd']==depth
        assert plans['balance_no_pause/eight']['amount_raw']==b
        assert plans['fixed/eight']['amount_raw']==f
        assert plans['balance_no_pause/reference']['amount_raw']==ref
    assert (oracle['cases'],oracle['invalid_rejected'])==(208,50)
    assert report['price_requests']==report['ballots']==report['market_credit']==0
    return '16 size comparisons, 208 oracle cases, 50 malformed inputs, 13 metadata refusals, 0 votes'


if __name__=='__main__':
    print('PASS',verify())
