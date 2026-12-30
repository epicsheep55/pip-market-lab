"""Assert hand-computed PIP-115 boundary outcomes and emit reproducible synthetic fixtures."""
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise RuntimeError('use CPython 3.12 -I -B -S')
sys.path.insert(0,str(HERE))
from oracle import J,Y,R,NAMES,PRICE,Example,at,fits,run,terms


PLAN = HERE.parents[1]/'channel_trial'/'Plan.md'
DESIGN = '86f06c49e2f61f8dbb19050d3bdfcbd97158298e25ddf53cac31d6723d0873eb'
def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def verify():
    assert digest(PLAN) == DESIGN
    assert [fits(0,t) for t in (96,97,98)] == [False,False,True]
    cases = {}
    def save(key,ex,rule='channel',cost='standard'):
        result = run(ex,rule,cost)
        edits = [[s,h,[b.opening,b.high,b.low,b.close] if b else None]
                 for (s,h),b in sorted(ex.edits.items())]
        assert key not in cases
        cases[key] = dict(end_hour=ex.end,names=ex.names,edits=edits,
                          rule=rule,cost=cost,expected=result)
        return result['comparison'],result['extra']
    def one(key,ex,hour,reason,credit,rule='channel'):
        data,extra = save(key,ex,rule)
        assert data['ledger'] == [[J,at(0),at(1),at(hour),reason,667301,credit,credit-667301]]
        assert data['cash'] == 8_000_000+credit-667301 and not data['unresolved']
        assert data['sales'] == 1 and data['fees'] == 2520 and data['locked'] == 46041
        assert data['positive'] == int(credit>667301) and data['best'] == credit-667301
        assert data['stops'] == int(reason=='stop')
        return data,extra

    # Last triggering integer low, net credit at that low, flat completed loss, outlay.
    boundaries = {'standard':(926118,567205,-54746,667301),
                  'ceiling':(931362,568684,-58226,669041),
                  'stress':(950369,568684,-70502,669041),
                  'existing':(862363,528071,-8705,621260),
                  'free':(850001,527000,0,620000)}
    for cost,(low,credit,flat,outlay) in boundaries.items():
        p = terms(cost)
        assert p.debit == outlay
        assert p.allowed(outlay*10) and not p.allowed(outlay*10-1)
        assert p.net_sale(PRICE,low) == credit and p.net_sale(PRICE,low+1) == credit+1
        assert 100*credit <= 85*outlay < 100*(credit+1)
        for delta in (0,1):
            data,_ = save(cost+'-boundary-'+str(delta),Example().signal().edit(1,low=low+delta),'hold',cost)
            h,reason,change = (97,'hold',flat) if delta else (2,'stop',credit-outlay)
            assert data['ledger'] == [[J,at(0),at(1),at(h),reason,outlay,change+outlay,change]]
            assert data['cash'] == 8_000_000+change and data['positive']==0 and data['best']==change
    assert 100*528071 == 85*621260
    assert terms('standard').net_sale(PRICE,1_200_000) == 735318

    # D=0 opens and lows do not enter selection or settlement.
    one('delay-hour',Example().signal().edit(0,opening=1_400_000,low=1),97,'hold',612555,'hold')
    for label,ex in [('strict-entry',Example().signal(close=PRICE)),
                     ('first-hour-high',Example().signal().edit(-126,high=1_010_000)),
                     ('first-hour-missing',Example().signal().gap(-126)),
                     ('signal-hour-missing',Example().signal().gap(-4))]:
        data,d = save(label,ex)
        assert data['sales'] == 0 and d['selected']==[] and data['best'] is None
    one('exclude-new-six',Example().signal().edit(-6,high=1_500_000),97,'hold',612555,'hold')
    duo = Example().signal().signal(0,Y).signal(0,R)
    _,d = one('priority',duo,97,'hold',612555,'hold')
    assert d['signals'][:3] == [(0,J),(0,Y),(0,R)] and d['selected']==[(0,J)]
    data,d = save('omission',Example(names=(R,Y)).signal(0,Y).signal(0,R),'hold')
    assert d['selected']==[(0,Y)] and set(data['passive'])=={Y,R}
    data,d = save('missing-buy',Example().signal().signal(0,Y).gap(1))
    assert d['missing_entry']==1 and d['selected']==[(0,J)] and data['cash']==8_000_000
    assert data['ledger']==[] and not data['unresolved'] and data['fees']==data['locked']==0
    assert data['passive'][J] is None and data['passive'][Y]==7_945_254

    # Entry at 1 means held lows 1..96 inclusive for Hold. A later open cannot erase the low.
    one('hold-stop-wins',Example().signal().edit(96,low=800000).edit(97,opening=1200000),
        97,'stop',489792,'hold')
    one('hold-sold-open',Example().signal().edit(97,opening=1200000,low=1),97,'hold',735318,'hold')
    one('gapped-stop',Example().signal().edit(1,low=800000).edit(2,opening=600000),
        2,'stop',367029)
    one('terminal-stop-wins',Example().signal().edit(118,low=800000).edit(119,opening=1200000),
        119,'stop',489792)
    one('channel-no-cap',Example().signal().edit(97,opening=1200000).edit(119,opening=700000),
        119,'end',428410)
    one('channel-stop-wins',Example().signal().edit(5,close=999999).edit(6,low=800000)
        .edit(7,opening=1200000),7,'stop',489792)
    one('channel-excludes-new-six',Example().signal().edit(4,low=950000).edit(5,close=980000)
        .edit(7,opening=1200000,low=1),7,'channel',735318)
    one('channel-strict-close',Example().signal().edit(11,close=999999),13,'channel',612555)
    one('channel-first-hour',Example().signal().edit(-60,low=950000).edit(5,close=980000),
        119,'end',612555)

    # Stop due at the decision open wins even when an unused earlier hour is missing.
    tie = Example().signal().gap(0).edit(5,low=800000).signal(6,Y).signal(12,Y,1020000)
    data,d = save('occupied-at-decision',tie)
    assert d['selected']==[(0,J),(12,Y)] and (6,Y) in d['signals']
    assert data['ledger'][0]==[J,at(0),at(1),at(6),'stop',667301,489792,-177509]
    assert data['ledger'][1]==[Y,at(12),at(13),at(119),'end',667301,612555,-54746]
    assert data['fees']==5040 and data['locked']==92082 and not data['unresolved']
    assert data['best']==-54746 and data['cash']==7_767_745
    for label,ex,rule,gap in [
            ('unused-hour-needed',Example().signal().gap(0),'channel','exit_history_missing'),
            ('held-gap',Example().signal().gap(8).signal(12,Y),'channel','held_missing'),
            ('missing-stop',Example().signal().edit(1,low=800000).gap(2),'hold','exit_missing'),
            ('missing-fixed',Example().signal().gap(97),'hold','exit_missing'),
            ('missing-channel',Example().signal().edit(5,close=999999).gap(7),'channel','exit_missing'),
            ('missing-end',Example().signal().gap(119),'channel','exit_missing')]:
        data,d = save(label,ex,rule)
        assert d['unresolved_reason']==gap and d['spendable']==7_332_699
        assert data['unresolved'] and data['cash'] is None and d['selected']==[(0,J)]
        assert data['sales']==data['stops']==0 and data['fees']==1260 and data['locked']==46041
        assert data['best'] is None and data['ledger']==[]
        assert data['passive'][J]==(7_945_254 if label=='unused-hour-needed' else None)
    data,_=one('unused-hour-hold',Example().signal().gap(0).gap(119),97,'hold',612555,'hold')
    assert data['passive'][J] is None
    data,d=save('keep-realized-prefix',Example().signal().edit(1,low=800000).signal(6,Y).gap(8,Y))
    assert data['cash'] is None and data['sales']==data['stops']==1
    assert data['fees']==3780 and data['locked']==92082 and data['best']==-177509
    assert d['spendable']==8_000_000-177509-667301

    for rule in ('hold','channel'):
        data,d=save('admit-last-'+rule,Example().signal(18),rule)
        assert d['selected']==[(18,J)] and data['ledger'][0][3]==at(115 if rule=='hold' else 119)
        data,d=save('too-late-'+rule,Example().signal(24),rule)
        assert d['signals']==[(24,J)] and d['selected']==[] and data['blocked']==0
        assert data['cash']==8_000_000 and not data['ledger']
    block = Example()
    for h in (0,6,12):
        block.signal(h,Y,1_010_000+h*1000).edit(h+1,Y,low=200000)
    block.signal(18,J).signal(18,Y,1_030_000)
    data,d = save('no-fallback',block)
    assert data['cash']==6_454_688 and data['sales']==data['stops']==3 and data['blocked']==1
    assert data['locked']==46041 and data['fees']==7560 and data['best']==-499757
    assert [r[5] for r in data['ledger']]==[667301,621260,621260]
    assert d['selected']==[(0,Y),(6,Y),(12,Y),(18,J)] and (18,Y) in d['signals']
    assert terms('standard',True).allowed(data['cash']) and not terms('standard').allowed(data['cash'])
    assert digest(PLAN)==DESIGN
    return dict(kind='synthetic only',plan_sha256=DESIGN,
                code_sha256={k:digest(HERE/k) for k in ('check.py','oracle.py')},
                count=len(cases),start=at(0),default_bar=[PRICE]*4,cases=cases)


if __name__=='__main__':
    result = verify()
    payload = (json.dumps(result,indent=2)+'\n').encode('ascii')
    path = HERE/'Synthetic.json'
    if path.exists():
        assert path.read_bytes()==payload
    else:
        path.write_bytes(payload)
    print(result['count'],'synthetic cases',sha256(payload).hexdigest())
