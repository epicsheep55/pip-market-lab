"""Verify explicit ten-start, two-cooldown and six-tick prefixes.

The caller identifies each file and digest separately in a signed-off release.
"""
from released_09 import D,nine,h,rep,read,emit
from pulse import FIRST,packet,emit as pulse_emit
from reference_attribution import export
from rank_choices import emit as choice_emit


def reconcile(manifest):
    p=read(*manifest['public'])
    floors=read(*manifest['floors'])
    r=read(*manifest['repeats'])
    assert p['starts']==10 and r['last']==10
    assert p['records'][:len(nine['records'])]==nine['records']
    assert p['sources']==floors['sources'] and p['sources'][:18]==nine['sources']
    assert floors['by_slot'][:9]==h['by_slot']
    assert r['analysis']['records'][:1]==rep['analysis']['records']
    emit(10,p,floors,r)
    export(p)
    choice_emit(p)


def tick(manifest):
    d=D.parent/'architecture'/'handoffs'
    before,rows=packet((d/'tick-01.json').read_bytes(),(d/'flags-01.csv').read_bytes(),FIRST)
    proofs,flags=[(d/manifest[k][0]).read_bytes()for k in ('tick','flags')]
    hashes=manifest['tick'][1],manifest['flags'][1]
    now,marks=packet(proofs,flags,hashes)
    assert now['slots']==6 and rows==marks[:len(rows)]
    assert before['timing_rows']==now['timing_rows'][:1]
    pulse_emit(proofs,flags,hashes)
