"""Audit schedule separation, tick flags and original timing picks on closed prefixes only."""
from datetime import datetime
from fractions import Fraction as F
from hashlib import sha256
from collections import Counter
from dependence import FIRST,SECOND,read_all,prefix,D,mean,close
from pulse import verify_flags,verify_timing,timestamp
import json


def distance(x,a,b):
    """Signed relative displacement from an interval. Zero means overlapping."""
    return x-min(max(x,a),b)


def study(packet):
    p=packet['tick']
    public=packet['public']
    rows=[r for r in packet['flags']if r['flag']=='YES']
    nines=[r for r in packet['flags']if r['flag']=='NO']
    assert len(rows)+len(nines)==len(packet['flags'])
    assert all(r['yes']=='9'for r in nines)
    grouped,flags=verify_flags(p,rows)
    timing=verify_timing(p,grouped)
    cutoffs=[timestamp('2026-12-26T21:00:00Z')+1200*j for j in range(public['starts'])]
    clock=[]
    for name,key,low,high in [('entry','market_utc',-120,0),('decision','decision_utc',-20,0),
                                ('exit','later_market_utc',900,1080)]:
        displacement=[]
        for row in rows:
            if not row[key]:
                continue
            time=timestamp(row[key])
            diffs=[distance(time,x+low,x+high)for x in cutoffs]
            displacement.append(min(diffs,key=abs))
        clock.append(dict(kind=name,observed=len(displacement),
                     possible_time_matches=sum(v==0 for v in displacement),
                     min_abs_gap_seconds=min(map(abs,displacement))if displacement else None,
                     max_abs_gap_seconds=max(map(abs,displacement))if displacement else None))
    changes=timing['rows']
    removal={x['start']:mean(y['difference']for y in changes if y['start']!=x['start'])for x in changes}
    adjacent=[j for j in range(len(cutoffs)-1) if cutoffs[j+1]-cutoffs[j]!=1200]
    assert not adjacent
    prices={x['slot']+1:x for x in p['timing_rows']if x.get('symbol')}
    for x in changes:
        row=prices[x['start']]
        late=row['delay']['value']
        bid=row['sale']['value']
        delta=F(499,5)*bid*(row['ask']-late)/(row['ask']*late)
        close(delta,x['difference'])
    return dict(tick_starts=p['slots'],public_starts=public['starts'],nines=len(nines),
       flags=flags,timing=timing,calendar=clock,omit_one_timing_start=removal,
       timing_signs=Counter(('positive'if r['difference']>0 else
          'negative'if r['difference']<0 else 'flat')for r in changes))


def run():
    a,b=read_all(FIRST),read_all(SECOND)
    prefix(a,b)
    data=dict(method='Post hoc time compatibility audit. Distances assume original comparison windows in Design.md. No raw times were consulted outside closed handoffs.',
       six=study(a),ten=study(b))
    blob=(json.dumps(data,indent=2,default=lambda x:round(float(x),12))+'\n').encode()
    f=D/'clock-comparison.json'
    if f.exists():
        assert f.read_bytes()==blob
    else:
        with f.open('xb')as handle:handle.write(blob)
    print(f.name,sha256(blob).hexdigest())
    for key in ('six','ten'):
        obj=json.loads(blob)[key]
        print(key,obj['calendar'])
        print(obj['timing_signs'],obj['timing']['observed_difference'],obj['omit_one_timing_start'])


if __name__=='__main__':
    run()
