"""Only synthetic integer hours and exact decimal balances. No ledger reads."""
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import json
import sys

HERE=Path(__file__).resolve().parent


def possible(d,symbol,hold,early,late,end):
    # At a decision during the sale hour, the previous lot still occupies the slot.
    return bool(symbol) and early<d<=late and d+1+hold<end


def nonbinding(settled,gap):
    return (settled-abs(gap))/10>=D('.62')


def render():
    early,late,end=12,36,103
    test=[(12,'X',24,False),(18,'',0,False),(24,'X',24,True),
          (30,'X',72,False),(36,'Y',24,True),(42,'X',24,False)]
    for d,s,h,expected in test:
        assert possible(d,s,h,early,late,end)==expected
    assert 30+1+72==end
    # Enumerate the occupation intervals as an independent witness.
    eligible={d for d,s,h,_ in test if s and d+1+h<end}
    released=eligible.intersection(set(range(late+1))-set(range(early+1)))
    assert released=={d for d,s,h,_ in test if possible(d,s,h,early,late,end)}=={24,36}
    assert early in eligible and late in eligible
    assert (eligible & set(range(early,late+1)))-released=={12}
    assert released-(eligible & set(range(early+1,late)))=={36}
    spread=D('.30')
    examples=[]
    for value,expected in [('6.4999',False),('6.5000',True),('6.5001',True)]:
        prior=D(value)
        after=prior-spread
        cap=min(D('.62'),after/10)
        assert nonbinding(prior,spread)==nonbinding(prior,-spread)==expected
        assert (cap==D('.62'))==expected
        examples.append([value,str(after),str(cap),expected])
    return (json.dumps(dict(synthetic=True,program=sha256(Path(__file__).read_bytes()).hexdigest(),
          time_unit='relative hours',early=early,late=late,exclusive_end=end,
          review_fields=['hour','symbol','planned_hours','possible'],reviews=test,
          possible_hours=sorted(released),spread=str(spread),
          balance_fields=['settled','after_gap','cap','full_cap_available'],balances=examples,
          limit='A possible slot still requires a valid order. Equality retains the full cap with zero cushion. No market records or additional evidence.'),
          indent=2)+'\n').encode('ascii')


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and
            sys.dont_write_bytecode and sys.flags.no_site):
        raise SystemExit('Use Python 3.12 -B -I -S')
    result=render()
    assert (HERE/'Synthetic.json').read_bytes()==result
    print('Synthetic boundaries verified',sha256(result).hexdigest())
