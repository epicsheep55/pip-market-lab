"""PIP-92. Challenge age, cadence and the downside of using more of a wait."""
import hashlib,json,runpy,sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
digest=lambda b:hashlib.sha256(b).hexdigest()
assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)
assert digest((HERE/'probe.py').read_bytes())=='ba219e502169c532a14aa67aad5c7af91a52e4990ae6d07b7b97cf5811a4031c'
assert digest((HERE/'Evidence.json').read_bytes())=='9482ca717a7cf4fb7ec7fc89971a09e1b327f464a523c6f0a2a2357cf82b2148'
p=runpy.run_path(str(HERE/'probe.py'))
p['declarations'].__globals__['__name__']=__name__


def check(folder):
    e,s=p['declarations'](folder)
    rows=[]
    for age in (119,120,121,150,180,210,240,270,299,300):
        ten=p['replay'](e,s,10,age,False)
        row=dict(oldest_seconds=age,ten_waited=ten['returned_after'],
                 ten_passed_at_return=ten['returned']['recent'],ten_if_observed_later=ten['same_feed_at_750ms']['recent'])
        assert not row['ten_waited']
        assert row['ten_passed_at_return']==(age<=120)
        assert row['ten_if_observed_later']==(age<300)
        if age<300:
            nine=p['replay'](e,s,9,age,False)
            row.update(nine_waited=nine['returned_after'],nine_passed_at_return=nine['returned']['recent'])
            assert row['nine_waited']==.75 and row['nine_passed_at_return']
        rows.append(row)
    # A later five-minute snapshot can lose a negative observation. Test the
    # raw per-sample output only. There is no claim about remembered warnings.
    create,now=p['trade'],p['T']
    trades=[create(1,False,wallet=p['D'],volume_in_usd='300',when=now-300)]
    trades.extend(create(i,True,when=now-150) for i in range(2,11))
    first,summary=p['observed'](e,trades,source='Shrine')
    e.time.t=now+.75
    delayed,late=p['observed'](e,trades+[create(11,False)],source='Shrine')
    assert first.dev_dumps==1 and not summary['recent']
    assert delayed.dev_dumps is None and late['recent']
    return dict(ages=rows,downside='At +0.75 s an adverse creator sale exactly 300 s old falls out '
                'of a new sample while a new outside sale appears. Prior state and other warnings excluded.')


if __name__=='__main__':
    a,b=map(check,p['setup']['SOURCES'])
    assert a==b
    data=p['setup']['canon'](dict(script=digest(Path(__file__).read_bytes()),results=a,
                                  scope='synthetic matched data in both source copies'))
    path=HERE/'Challenge.json'
    if sys.argv[1:]==['--record']:
        with path.open('xb') as f:f.write(data)
    else:assert len(sys.argv)==1
    assert path.read_bytes()==data
    print('PASS',digest(data))
