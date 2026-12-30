"""PIP-189 challenge preserving the earlier contract and low-breadth fixture failures."""
import hashlib
import json
import math
from pathlib import Path
import sys

if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and
        sys.flags.no_site and sys.dont_write_bytecode):
    raise SystemExit("Requires Python 3.12 -I -S -B")

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
sys.path.insert(0,str(HERE))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


local={'scenarios2.py':'3de6ee01fc7b48c187d674b277dd1126f9a031b3ea8693dc9e10bbf12c2a1e9a',
       'Proof-2.json':'cc19511fb9cc749858658a3bdfb78daef76de810dbd3b291a71be460bd257cb2',
       'correlation2.py':'f9771c09a00448de6d6cee1c1203d3f209e97379e5c51f65f101dde4d67b30c2',
       'Correlation-failure.md':'bf38b43896a0b5bcf20536c03c0a8154c4a5660ac6c0b1b829d28f825e47d33e',
       'Initial.txt':'aaaf094a4158eae6df37aff53b42fe0f848b3e649a7f0a0e3d95cd22de60f9f7'}

for k,v in local.items():
    assert digest(HERE/k)==v,k
before=json.loads((HERE/'Proof-2.json').read_bytes())
for k,v in before['sources'].items():
    assert digest(LAB/k)==v,k

import correlation2
import scenarios as first
import scenarios2 as second


def edge():
    # A genuine score witness. A true top under one rule is absent under the
    # other at equality, so the raw threshold drops from two to one.
    observed=correlation2.checks()
    support={}
    for key in ('low_breadth','at_threshold','mixed_boundary'):
        v=observed[key]
        p=first.rank({9:v['reversion'],11:v['adaptive']},v['available'],v['positive'])
        assert p['family'] is None
        support[key]=p['raw_count']
    assert support=={'low_breadth':2,'at_threshold':1,'mixed_boundary':2}
    # Use unrounded binary64 until the final net floor. Round separately for
    # reproducing the original descriptive gross movement.
    ratio=25/14
    actual=first.delta(420000,ratio)
    rounded=first.delta(420000,round(ratio,12))
    gross=math.floor(420000*round(ratio,12))-420000
    assert (actual,rounded,gross)==(320803,320802,329999)
    return dict(correlation=observed,raw_support=support,
                price_precision=dict(entry=14,exit=25,ticket=420000,
                                     net=actual,premature_rounding=rounded,descriptive_gross=gross))


def run():
    repeated=dict(chronology=first.tests(),ranking=first.ranking_checks(),
                  membership=second.membership(),simultaneous=first.timing_checks(),
                  unresolved=first.gaps(),budget=first.budget_checks(),fixed=second.controlled())
    for key,value in repeated.items():
        assert value==before[key],key
    record=dict(program=digest(Path(__file__)),synthetic_only=True,
                sources=before['sources'],revision_sources=local,**edge(),**repeated)
    payload=(json.dumps(record,sort_keys=True,indent=2)+'\n').encode('ascii')
    dst=HERE/'Proof-3.json'
    if not dst.exists():
        with dst.open('xb') as out:
            out.write(payload)
    assert dst.read_bytes()==payload
    print(digest(dst))


if __name__=='__main__':
    run()
