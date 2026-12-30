"""Reproduce an authorized public prefix. No searching, collection or execution.
The caller supplies the exact normalized bytes and independent approved hashes.
Final comparison functions have separate gates and are not called here.
"""
from depth_contract import LABELS,bind,scheduled
from depth_publish import publish
from hold_verify import check as hold_check
from affordability_check import check as ticket_check
from pathlib import Path
from hashlib import sha256
from contextlib import redirect_stdout
import io,json,sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'engineering'))
import affordability_exact as peer


def preserve(stem,info):
    target=HERE/stem
    b=(json.dumps(info,indent=2,default=str)+'\n').encode()
    if target.exists():
        assert b==target.read_bytes(),'previous review changed'
    else:
        with target.open('xb')as w:w.write(b)
    return sha256(b).hexdigest()


def review(packets):
    seq=list(packets)
    assert 3<=len(seq)<18
    frames,pins=bind(seq)
    assert list(frames)==list(LABELS[:len(seq)])
    for key,frame in frames.items():
        if frame['clock']is not None:assert -60<=frame['clock']-scheduled(key)<92
    label=seq[-1][0]
    prior='1ab'if label=='2a'else seq[-2][0]
    old=json.loads((HERE/('depth-coverage-'+prior+'.json')).read_bytes())
    assert old['hashes']=={k:h for k,h,_ in seq[:-1]}
    with redirect_stdout(io.StringIO()):publish(label,seq)
    raw=(HERE/('depth-coverage-'+label+'.json')).read_bytes()
    depth=json.loads(raw)
    holding=hold_check(seq[2:])
    ticket=ticket_check(seq[2:])
    assert not holding['complete'] and not ticket['complete']
    scope={k:frame for k,frame in frames.items() if k not in ('1a','1b')}
    other=peer.assess(scope)
    evidence=[r for r in depth['events']if r['start']>=2]
    assert other['baseline_entries_due']==len(evidence)
    assert other['baseline_exits_due']==sum('later'in x['coverage']for x in evidence)
    for heading,phase in [('baseline_entries_supported','buy'),('baseline_static_supported','same'),
                          ('baseline_sales_supported','later')]:
        assert other[heading]==sum(x['coverage'].get(phase,False)for x in evidence)
    for key,field in [('usable_reference_frames','marks'),('released_frames','released'),
                      ('released_pairs','released_pairs')]:
        assert other[key]==ticket['coverage'][field]
    for asset,study in holding['results'].items():
        assert 'rows'not in study and study['long_minus_eight']is None
        if asset=='WSOL':continue
        same=[r for r in evidence if r['token']==asset and not r['via']]
        assert study['phases']['same']['priced']==sum(r['coverage']['same']for r in same)
        assert study['phases']['short']['priced']==sum(r['coverage'].get('later',False)for r in same)
    proof=dict(digests=ticket['inputs'],checker=sha256((HERE.parent/'engineering'/'affordability_exact.py').read_bytes()).hexdigest(),coverage=other)
    fingerprints={'depth':sha256(raw).hexdigest()}
    for stem,obj in [('holding',holding),('affordability',ticket),('peer',proof)]:
        fingerprints[stem]=preserve(stem+'-coverage-'+label+'.json',obj)
    return dict(label=label,sha256=fingerprints,peer=other,matched=depth['matched_support'],
                observed=depth['route_support'],legs=depth['leg_occurrences'],
                latest=[(r['token'],r['via'],r['coverage'])for r in depth['events'][-6:]],
                delayed_seconds=depth['events'][-1]['chain_seconds'],
                ticket=ticket['partial_coverage'],
                holdings={k:[s['priced']for s in x['phases'].values()] for k,x in holding['results'].items()})
