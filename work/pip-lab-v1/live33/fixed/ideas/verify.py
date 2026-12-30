"""Read-only PIP-332 verification. Run under Python 3.12 -B -I -S."""
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys

HERE=Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE/name).read_bytes())


def unpack(s):
    return sha256((HERE/s).read_bytes()).hexdigest()


def inputs():
    assert unpack('Sources.json')=='e203fd1b63c6f176f20df3b9df52018a9b94808a5594d59bc11b52a876bc3c90'
    assert unpack('Owners.json')=='50937147b5c58ac580b91e2265e065bc7c574344f5b3d0ffa75c73d92dda8936'
    pins=read('Sources.json')
    for name,h in pins.items():
        assert unpack(name)==h,name
    stage=read('../../operator/trial02.json')
    files=(set(read('residual/Plans.json')['staged_sha256'])
           |set(read('residual/CeilingWitness.json')['sha256'])
           |{'data/entry_quotes.py','data/route_preview.py','live/admission.py','live/routes.py'})
    for name in files:
        assert unpack('../../operator/trial02/'+name)==stage[name],name
    owners=read('Owners.json')
    assert [o['id'] for o in owners]==['ideas','residual','critic']
    assert all(set(o)=={'id','task','file'} and o['task'] and o['file'] in pins for o in owners)


def repeat(name,fn,evidence):
    obj=runpy.run_path(str(HERE/(name+'.py')))[fn]()
    assert obj==read(evidence+'.json'),name
    return obj


def verify():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
            and sys.dont_write_bytecode and sys.flags.no_site):
        raise SystemExit('Use Python 3.12 -B -I -S')
    inputs()
    repeat('residual/plans','check','residual/Plans')
    repeat('lead/review','report','lead/Result')
    repeat('residual/ceiling','check','residual/CeilingWitness')
    failure=repeat('residual/unsupported','check','residual/Unsupported')
    repeat('critic/adverse','verify','critic/Adverse')
    migration=runpy.run_path(str(HERE/'critic/migration.py'))['verify']()
    assert migration['synthetic']['None']==('YES','YES','NO',0,False)
    assert migration['synthetic']['True']==('YES','YES','YES',88,True)
    duplicate=repeat('critic/band','verify','critic/Band')
    assert duplicate['identical_projected_context'] and [v['band'] for v in duplicate['cases']]==[True,False]
    result=repeat('lead/reconcile','reconcile','lead/Reconciliation')
    rows=result['reference']
    assert [r['amount'] for r in rows]==[500000,750000,820000]
    assert [r['market_bands_and_quoted_vote']['minimum'] for r in rows]==[515000,752500,819000]
    assert [r['reference_yes'] for r in rows]==[9]*3
    assert all(r['approved'] is r['plan_pass'] is False for r in rows)
    assert [v['yes'] for v in failure['results']]==[9,7]
    assert not any(k=='live' or k.startswith(('live.','data.')) for k in sys.modules)
    return '50/75/82 cents, each 9 of 12, zero approvals, same-minimum price refusal reproduced'


if __name__=='__main__':
    print('PASS',verify())
