"""Independent, offline-only source, projection and boundary checks. No publisher code is imported."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import runpy
import sys

HERE=Path(__file__).resolve().parent
WORLD=HERE.parent
def module(path):return runpy.run_path(str(HERE/path))
def sha(b):return hashlib.sha256(b).hexdigest()

def boundary():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
        raise RuntimeError('Run using Python 3.12 -B -I -S')
    def offline(event,args):
        if event in ('socket.connect','socket.getaddrinfo','socket.bind','socket.sendto','subprocess.Popen','os.system'):
            raise RuntimeError('offline only')
    sys.addaudithook(offline)

def evaluate():
    owned=json.loads((HERE/'Owners.json').read_bytes())
    assert [x['id'] for x in owned]==['challenge','reference','critic']
    assert len(set(x['task'] for x in owned))==3
    assert all(set(x)=={'id','task','file'} and (HERE/x['file']).is_file() for x in owned)
    e=module('evidence.py')
    package=e['package']
    guard=e['g']
    controls=guard['controls']()
    assert sum(controls.values())==90
    nonpaths=['/absolute','../other','first/../other','C:/elsewhere','first/rows.jsonl:stream',
              'first\\rows.jsonl','first//rows.jsonl','first/./rows.jsonl','~secret']
    for rel in nonpaths:
        try:e['inert'](HERE,rel)
        except ValueError as ex:assert str(ex)=='unsafe_path'
        else:raise AssertionError('unexpected path')
    packs={k:package(k) for k in ['dataset','opportunity','execution']}
    packs['regions']=package('opportunity/regions',e['FACTS']['opportunity'])
    summary=Counter()
    countries=set()
    for data in packs.values():
        summary['rows']+=data['rows']
        summary['marks']+=data['details']['present']['price']
        summary['priors']+=data['details']['present']['prior']
        countries.update(data['details']['country'])
    assert summary=={'rows':11624,'marks':1368,'priors':0} and len(countries)==18
    overlay=module('overlay.py')['check']()
    assert overlay['adds_listings']==0
    visual=module('reference/verify.py')['verify']()
    timing=module('critic/verify.py')['verify']()
    assert timing['cases']==80 and visual['real_inventory_rows']==0
    checked=module('filing_audit/verify.py')['verify']()
    projection=module('filing_audit/projected.py')['check']()
    observed=e['inputs']()
    other=module('extended.py')['verify']()
    return dict(scope='Four directory packages, archived projections and separate authoritative documents',
                observations=dict(summary),market_country_labels=len(countries),packages=packs,
                ledger=observed,regional_and_industry=other,us_history=overlay,
                extended_labels=module('reference/extended/verify.py')['verify'](),
                independent_nport=checked,issued_nport=projection,clocks=module('critic/clocks.py')['verify'](),
                inert_fixtures=dict(values=controls,path_refusals=len(nonpaths),timing=timing,display=visual),
                inventory_has_trading_authority=False,network_calls_by_this_verifier=0,
                input_contract=sha((WORLD/'Contract.md').read_bytes()))

def payload():
    return (json.dumps(evaluate(),sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')

if __name__=='__main__':
    boundary()
    b=payload()
    assert b==(HERE/'Receipt.json').read_bytes()
    print('Source and projection checks reproduced',sha(b))
