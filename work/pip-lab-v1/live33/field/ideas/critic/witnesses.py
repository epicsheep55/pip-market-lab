"""Synthetic economic boundary witnesses only. No operator imports or row scoring."""
from fractions import Fraction as Q
from hashlib import sha256
from pathlib import Path
import json
import sys

HERE=Path(__file__).resolve().parent

def amounts(returned,mode='fixed_2c',rate='1',low='100',high='102'):
    """Amounts are exact microdollars, not displayed percentages."""
    conversion=Q(rate)
    required=500000*max(Q(1),conversion)*Q(19,20)
    gross=returned*min(Q(1),conversion)
    fixed=gross-2*{'fixed_2c':20000,'fixed_3c':30000}[mode]
    def margin(price):
        if price is None:
            return None
        # 50,000 lamports is 0.00005 SOL. One rounding unit is 100 microdollars.
        n=Q(price)*50
        return gross-200*(-(-n//100))-required
    return fixed-required,margin(low),margin(high)


def render():
    fixtures={
        'fixed_equal':(515000,'fixed_2c',(0,30000,29800)),
        'fixed_one_below':(514999,'fixed_2c',(-1,29999,29799)),
        'other_fixed_equal':(535000,'fixed_3c',(0,50000,49800)),
        'cheapest_one_below':(484999,'fixed_2c',(-30001,-1,-201)),
        'price_range_straddles':(485001,'fixed_2c',(-29999,1,-199)),
        'worst_equal':(485200,'fixed_2c',(-29800,200,0)),
        'clean_margin':(490000,'fixed_2c',(-25000,5000,4800)),
    }
    for returned,mode,expected in fixtures.values():
        assert amounts(returned,mode)==expected
    assert amounts(490000,high=None)==(-25000,5000,None)
    assert amounts(490000,rate='0.995')==(-27450,2550,2350)
    assert amounts(490000,rate='1.005')==(-27375,2625,2425)
    # A single atom matters at either equality. Never round a percentage to decide.
    assert amounts(515000)[0]==0 and amounts(514999)[0]<0
    assert amounts(484999)[1]<0
    assert amounts(490000)[0]<0<amounts(490000)[2]
    # Synthetic aggregate counts cannot establish a same-row intersection.
    split={'A':(True,False,False),'B':(False,True,True)}
    joined={'A':(True,True,True),'B':(False,False,False)}
    assert tuple(map(sum,zip(*split.values())))==tuple(map(sum,zip(*joined.values())))
    assert sum(all(row) for row in split.values())==0 and sum(all(row) for row in joined.values())==1
    proof=dict(synthetic=True,source=sha256(Path(__file__).read_bytes()).hexdigest(),
               entry_atoms=500000,sol_usd=[100,102],usdc_usd=1,
               fields=['returned_atoms','fixed_mode',['fixed_margin','low_SOL_margin','high_SOL_margin']],
               unit='micro-USD relative to 95% of quoted debit before rent',
               strict_comparison='A negative margin is below the floor. Zero is equality.',
               examples=fixtures,
               join_fields=['pair','bound_mark','non_fee_evidence'],
               equal_totals=[split,joined],
               limit='No real record examined. Missing fields cannot establish a same-row fee-only difference.')
    return (json.dumps(proof,separators=(',',':'))+'\n').encode('ascii')


if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
    value=render()
    assert (HERE/'Witnesses.json').read_bytes()==value
    print('Arithmetic witnesses verified',sha256(value).hexdigest())
