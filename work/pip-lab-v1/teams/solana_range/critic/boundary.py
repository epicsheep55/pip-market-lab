"""Synthetic decision-time challenges around the split. All times are integer offsets."""
import json
from hashlib import sha256
from pathlib import Path
import sys


def path(left, right, signals, missing=(), stop_lows=(), allowed=('JUP','PYTH','RAY')):
    """A flat-price calendar with predeclared trigger flags and enough cash."""
    buys, exits, deposits, blocked, cancelled = [], [], [], [], []
    position = pending = due = None
    frozen = False
    for h in range(left, right):
        # At each stamp observe the position before applying this open's sale.
        if h in signals and h % 6 == 0 and h + 49 < right:
            if position is not None:
                blocked.append(h)
            else:
                choice = next((name for name in allowed if name in signals[h]
                               and not any((name,t) in missing for t in range(h-25,h))), None)
                if choice:
                    pending = choice, h+1
        if pending is not None and h == pending[1]:
            name, start = pending
            pending = None
            if (name, h) in missing:
                cancelled.append(h)
            else:
                assert position is None
                position, due = name, start+48
                buys.append((name,h))
                if name not in deposits:
                    deposits.append(name)
        if position is not None:
            if (position, h) in missing:
                frozen = True
                break
            if h == due:
                exits.append((position,h))
                position = due = None
            elif (position,h) in stop_lows:
                due = h+1
    assert len(buys) == len(exits)+int(frozen)
    return dict(buys=buys, exits=exits, deposits=deposits, occupied=blocked,
                cancelled=cancelled, unresolved=frozen)


def checks():
    # Zero is the August reset. There are 120 synthetic hours on each side.
    names = ('JUP','PYTH','RAY')
    signals = {-54:names,-48:names,-6:names,0:names,6:names}
    first = path(-120,0,signals)
    second = path(0,120,signals)
    joint = path(-120,120,signals)
    assert first['buys']==[('JUP',-53)] and first['exits']==[('JUP',-5)]
    assert second['buys']==[('JUP',1)] and second['occupied']==[6]
    assert joint['buys']==[('JUP',-53),('JUP',1)] and joint['occupied']==[-48,-6,6]
    assert joint['deposits']==first['deposits']==second['deposits']==['JUP']
    near = {-48:names,0:names,6:names}
    assert not path(-120,0,near)['buys']
    carry = path(-120,120,near)
    assert carry['buys']==[('JUP',-47),('JUP',7)] and carry['occupied']==[0]
    simultaneous = path(-120,120,near,stop_lows={('JUP',-1)})
    assert simultaneous['exits'][0]==('JUP',0) and simultaneous['occupied']==[0]
    early = path(-120,120,near,stop_lows={('JUP',-2)})
    assert early['exits'][0]==('JUP',-1) and early['buys'][1]==('JUP',1)
    missing = path(-120,120,near,missing={('JUP',-9)})
    assert missing['unresolved'] and not missing['exits'] and len(missing['buys'])==1
    gap_at_sale = path(-120,120,near,missing={('JUP',1)})
    assert gap_at_sale['unresolved'] and not gap_at_sale['exits']
    warm = path(0,120,near,missing={('JUP',-25)})
    assert warm['buys']==[('PYTH',1)]
    # A known gap in the delay hour lies outside the decision data and holding interval.
    assert path(0,120,near,missing={('JUP',0)})['buys']==[('JUP',1)]
    cancel = path(0,120,near,missing={('JUP',1)})
    assert cancel['cancelled']==[1] and cancel['buys']==[('PYTH',7)]
    assert cancel['deposits']==['PYTH'] and not cancel['unresolved']
    omit = path(-120,120,near,allowed=names[1:])
    assert omit['buys']==[('PYTH',-47),('PYTH',7)]
    return dict(synthetic_only=True,relative_hours=True,full=joint,first=first,second=second,
                carry=carry,sale_at_decision=simultaneous,sale_before_decision=early,
                missing_held=missing,missing_due=gap_at_sale,missing_context=warm,
                missing_selected_fill=cancel,leave_out_JUP=omit)


if __name__ == '__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site
            and sys.flags.isolated and sys.dont_write_bytecode):
        raise SystemExit('Use Python 3.12 -I -B -S')
    here = Path(__file__)
    answer = checks()
    answer['source'] = sha256(here.read_bytes()).hexdigest()
    payload = (json.dumps(answer,indent=2,sort_keys=True)+'\n').encode('ascii')
    dest = here.with_name('Boundary.json')
    if not dest.exists():
        with dest.open('xb') as out:
            out.write(payload)
    assert dest.read_bytes()==payload
    print(sha256(payload).hexdigest())
