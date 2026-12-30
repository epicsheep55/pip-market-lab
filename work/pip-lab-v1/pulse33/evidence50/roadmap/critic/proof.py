"""Read only fixed public summaries. No receipt acquisition, simulation or page execution."""
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[6]
PINS = {
    'pulse33/evidence50/roadmap/Roadmap.txt': '92ee818dc74727be8464cff665deb439947dc8126ef0d1ee23acb02262117b0e',
    'progress50/evidence/round35/Review.md': 'cc3c848603636ad42b8d4c0e3cf9631025b833dc3e4d4e753cb2ec9b992f7dc4',
    'live33/evidence50/Result.json': 'b2823e3ba95e5dbb01ebd6644c5b7a368955ea7cc0138dc04eab5758c022cbc6',
    'live33/fixed/evidence50/Review.md': 'af2311895eac6af038d39acbc0f44b31f6d99618a6a5c06481812895b71005cd',
    'live33/fixed/evidence50/field4/Review.md': 'a4038af0a35d6c486e8531c69d1d039b34b37bf09d11044a04e020854d6a0316',
    'live33/fixed/operator/sixty/Report.md': 'c48735fb40eea3eb92761595327be5d302d0ebd07f8882cfb57ab64039e10cd2',
    'desks33/route_roles/Review.md': '5e8f20cca7056c587006370a160be76898762ce7a5753199e4cffb3a4a5d5733',
    'live33/fixed/operator/native/Report.md': 'c0546d03fa7c326560b67df393699d23bfe52fb2e1a9f5ca1b0ba6b195dcd5ab',
    'pulse33/evidence50/ten/TenReview.md': 'bb8f5eccecf2c8a71120023fe436890a7bdbb1540cda5ff44ce6737120c16a7a',
    'pulse33/execution/depth/Review.md': '7d89303fa4062d053770b21b087235769dc9ca00c128c55fef447a61ebcb05b9',
    'pulse33/operator/paper/forward/Review.md': 'e3893f7db0711e000fa5f86dab1b5e008b8eaebf7b34c3fb5c61cef05923b64c',
    'live33/fixed/operator/study/Report.md': 'a9f9ae3115db70201d89b7bd8ea5e1f2325c60f8ff459312eeb770d7e61f91c6',
}
SOURCES = {'work/pip-lab-v1/'+p:h for p,h in PINS.items()}


def proof():
    texts = []
    for name, pin in SOURCES.items():
        source = (ROOT/name).read_bytes()
        if sha256(source).hexdigest() != pin:
            raise ValueError('Reassess changed source '+name)
        texts.append(source.decode('utf8'))
    page, criteria, old, fixed, independent, sixty, roles, native, ten, depth, forward, earlier = texts
    model = json.JSONDecoder().raw_decode(page.split('const model=',1)[1])[0]
    original = json.loads(old)
    score = [[s['gone'],s['n']] if s.get('n') else None for s in model['steps']]
    statuses = [x[0] for x in model['steps'][0]['todo']]
    checks = {
        'score': score == original['score'] == [[1,4],[0,1],[0,1],[0,100],[0,4],None],
        'market_items': statuses == ['done','wait','wait','wait'],
        'first_review': 'first original qualifying PumpSwap' in criteria and
                        'Migration, Rug Guard and Macro Chief YES, and no veto' in criteria,
        'pair_then_cost': '500,000 micro-USDC' in criteria and '74 bps' in criteria and
                          'at most 62¢' in criteria and '47.5¢ after both fees before rent' in fixed,
        'historical': 'None passed every check' in model['lead'] and
                      model['history']['0']['restart']['counts']['sales']==0,
        'earlier': 'Five entry checks, zero usable pairs' in earlier and
                   'zero had Macro Chief approval' in fixed,
        'older_approvals': '11 were stored approvals' in roles and 'aggregate tables only' in roles,
        'risk': '| 1, 1 | Supported | Held | Unknown | Reverse response |' in roles,
        'lot_and_tolerance': '614,086,023' in independent and '74 bps' in independent,
        'size_and_rejection': '600,000 micro-USDC' in sixty and '3.6345% impact' in sixty
                              and 'Zero of three original assignments' in independent,
        'illustrations': 'two synthetic pairs' in native and 'zero new market observations' in native,
        'stocks': 'Four capped scenarios therefore stayed idle' in ten and
                  'eight modeled sales share one symbol and time interval' in ten,
        'project': 'All ten recorded job intervals intersected' in ten and
                   'It contains no observed performance' in forward,
        'spot': 'The $8 control remained cash throughout' in depth and 'at least $10' in depth,
    }
    failed = [k for k,v in checks.items() if not v]
    if failed:
        raise ValueError(failed)
    return dict(checks=len(checks), sources=len(SOURCES), results=checks, score=score, market_items=statuses,
                native=dict(pairs=0,assigned=3,entry='supported',unwind='held',risk='unknown'),
                credit_added=0, verified_trades=0, live_authority=False,
                limit='Only published summaries reviewed. No later original, approval, sale or execution inferred.')
