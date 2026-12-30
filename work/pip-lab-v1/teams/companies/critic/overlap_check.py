"""Supplement. Reject any one-cent excess over a hypothetical 10% issuer-level cap."""
from pathlib import Path
from fractions import Fraction as Q
import sys
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import check as c, reconcile as r, holdings as h
def room():
    pins=(here/'Holdings.json').read_bytes()
    assert c.sha(pins)=='352152e2737b7af3a3d097e05c116516a48b6449fc78b1bd384515a3deb0686a'
    assert c.serialize(h.evaluate())==pins
    look={'NVIDIA':h.values['NVDA'],'Alphabet':h.values['GOOGL']+h.values['GOOG']}
    result={}
    for name,value in look.items():
        underlying=Q(32000*value,h.nav)
        x=100*(4000-underlying)
        cents=x.numerator//x.denominator
        assert 0<cents<400000
        assert underlying+Q(cents,100)<=4000<underlying+Q(cents+1,100)
        result[name]={'indirect_dollars':c.display(underlying,10),'room_cents':cents,
            'too_large_cents':cents+1,'excess_of_3100_direct':c.display(underlying+3100-4000,8)}
    return dict(script=c.sha(Path(__file__).read_bytes()),base_sha256=c.sha(pins),
        total_matches=len(look),maximum_per_issuer=4000,fixed_SPY=32000,as_of='2025-09-30',
        hypothetical_cent_room=result,remaining_cents=800000-sum(x['room_cents'] for x in result.values()))
if __name__=='__main__':r.save('Room.json',room())
