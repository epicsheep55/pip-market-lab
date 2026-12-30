"""PIP-202 independently set adversarial clocks. This file uses no strategy engine."""
from pathlib import Path
from datetime import datetime,timezone
from hashlib import sha256
import json, csv, io, sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
SRC=ROOT.parent/'growing_book'
UTC=timezone.utc
H=3600
START=8000000
FLAT=620000
FEES={'standard':(20,3100),'stress':(50,6200),'lower':(10,310)}
MONTHS=('2025-01','2025-02')


def check_runtime():
    assert sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site and __debug__


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def save(name,data):
    path=HERE/name
    if isinstance(data,bytes):
        content=data
    else:
        content=(json.dumps(data,indent=2,sort_keys=True,allow_nan=False)+'\n').encode()
    if path.exists():
        assert path.read_bytes()==content,name
    else:
        with path.open('xb') as f:
            f.write(content)


def write_table(name,data):
    fh=io.StringIO(newline='')
    writer=csv.DictWriter(fh,fieldnames=list(data[0]),lineterminator='\n')
    writer.writeheader()
    writer.writerows(data)
    save(name,fh.getvalue().encode())


def stamp(label):
    return int(datetime.fromisoformat(label+'-01').replace(tzinfo=UTC).timestamp())


def month(t):
    return datetime.fromtimestamp(t,UTC).strftime('%Y-%m')


def raw_net(stake,ratio,cost):
    bp,fixed=FEES[cost]
    raw=int(stake*ratio)
    coefficient=pow((10000-bp)/10000,2)
    credit=int((stake*coefficient)*ratio)
    return raw-stake,credit,credit-stake-2*fixed


T0=stamp('2025-02')


def event(hour,outcome,observed,ratio=None,ticker='BTCUSDT'):
    d=T0+H*hour
    assert d%(6*H)==0 and hour<observed
    assert (ratio is None)==(outcome in ('no_entry','unpriced'))
    return dict(decision=d,entry=d+H,observed=T0+observed*H,kind=outcome,
                ratio=ratio,symbol=ticker,native=FLAT,
                net=None if ratio is None else raw_net(FLAT,ratio,'standard')[2])


def block(role,rows,left='2025-01',right='2025-03'):
    return dict(earliest=stamp(left),right=stamp(right),role=role,duration=12,events=rows)


def clocks():
    cases=[]
    def add(name,roles,first,second,bought,marker=None,loss=None):
        cases.append(dict(name=name,roles=roles,books={1:block(1,first),2:block(2,second)},
                          purchases=bought,states=marker or {},loss=loss))
    time=lambda h,ratio=1.10:event(h,'time',h+13,ratio)
    gap=lambda h,j:event(h,'unpriced',j)
    sale=lambda h,j:event(h,'stop',j,.85)
    add('switch_does_not_sell_at_cutoff',[1,2],[time(-6)],[time(0),time(18)],[-6,18],
        {0:'overlap',6:'occupied',12:'no_start',18:'bought'})
    add('equal_sale_stamp',[1,2],[sale(-6,6)],[time(6),time(24)],[-6,24],
        {0:'occupied',6:'overlap',12:'no_start'})
    add('sale_hour_just_completed',[1,2],[sale(-6,5)],[time(6),time(24)],[-6,6,24],
        {0:'occupied',6:'bought'})
    add('cash_does_not_sell',[1,0],[time(-6)],[time(0),time(18)],[-6],{0:'cash',6:'cash',12:'cash'})
    add('unpriced_while_in_cash',[1,0],[gap(-6,4)],[],[-6],{0:'cash',6:'halted'},['open_position',4])
    add('held_to_month_boundary',[1,0],[sale(-6,0)],[],[-6],{0:'cash',6:'cash'})
    add('inactive_source_required_at_equality',[0,2],[],[gap(-6,-1)],[],
        {-6:'cash',0:'censored',6:'halted'},['source_censored',0])
    add('inactive_source_pending_gap',[0,2],[],[gap(-6,5)],[],
        {0:'no_start',6:'censored',12:'halted'},['source_censored',6])
    add('missing_source_during_carry',[1,2],[time(-6)],[gap(-6,-1)],[-6],
        {0:'occupied',6:'occupied',12:'censored'},['source_censored',12])
    add('missing_source_cannot_displace_old_sale',[1,2],[sale(-6,0)],[gap(-6,-1)],[-6],
        {0:'occupied',6:'censored'},['source_censored',6])
    add('skipped_start_has_later_gap',[1,2],[time(-6)],[gap(0,4)],[-6],
        {0:'overlap',6:'occupied',12:'censored'},['source_censored',12])
    add('unused_gap_cannot_censor',[1,0],[time(-6)],[gap(-6,-1)],[-6],{0:'cash',12:'cash'})
    add('gap_in_unused_role_is_local',[1,1],[time(-6),time(18)],[gap(-6,-1)],[-6,18],
        {0:'occupied',18:'bought'})
    add('unfilled_buy_is_not_a_gap',[1,0],[event(-24,'no_entry',-23),time(-6)],[],[-6],
        {-24:'no_entry',-18:'no_start',-6:'bought',0:'cash'})
    add('known_gain_then_unpriced',[1,2],[time(-36),gap(-12,-3)],[time(6)],[-36,-12],
        {-6:'occupied',0:'halted'},['open_position',-3])
    add('uncapped_growth',[1,1],[time(-60,10.00),time(-36,1.01),sale(-12,-6)],[],[-60,-36,-12])
    add('sale_stamped_before_boundary',[1,0],[sale(-6,-1)],[],[-6],{0:'cash'})
    add('last_opening_sale_window',[1,2],[],[time(654,1.123456789)], [654],{660:'occupied',666:'occupied'})
    add('cash_then_first_free',[0,2],[time(-6)],[time(0),time(18)],[0,18],{-6:'cash',0:'bought',18:'bought'})
    add('all_cash',[0,0],[time(-6)],[time(0)],[],{-6:'cash',0:'cash'})
    return cases


def scores():
    # One prior observation hour that ends at cutoff is not eligible.
    time=lambda h:event(h,'time',h+13,1.10)
    up=raw_net(FLAT,1.10,'standard')[2]
    cases=[]
    def add(name,rows,expected,status,**counts):
        cases.append(dict(name=name,book=block(1,rows,left='2024-12'),score=expected,status=status,counts=counts))
    add('earlier_entry_settles_this_month',[time(-750)],up,'positive',earlier_opens=1,closed=1)
    add('prior_sale_too_old',[time(-762)],0,'idle',earlier_opens=0,closed=0)
    add('end_hour_is_not_strictly_prior',[event(-6,'stop',-1,.85)],0,'idle',pending=1,boundary=1)
    add('one_hour_before_boundary',[event(-6,'stop',-2,.85)],raw_net(FLAT,.85,'standard')[2],
        'nonpositive',pending=0,closed=1)
    add('next_month_pending',[time(-6)],0,'idle',pending=1,boundary=0)
    add('decision_at_cutoff',[time(0)],0,'idle',pending=0)
    add('canceled_entry',[event(-6,'no_entry',-5)],0,'idle',no_entry=1,closed=0)
    add('known_gap_even_before_prior_month',[event(-762,'unpriced',-750)],None,'missing',gap=T0-750*H)
    add('known_gap_after_profit',[time(-36),event(-6,'unpriced',-2)],None,'missing',known_net=up,closed=1)
    add('gap_exactly_at_boundary',[time(-36),event(-6,'unpriced',-1)],up,'positive',boundary=1,pending=1)
    add('future_gap_ignored',[time(-36),event(-6,'unpriced',3)],up,'positive',pending=1)
    add('future_decision_and_gap_ignored',[time(-36),event(0,'unpriced',3)],up,'positive',pending=0)
    for field,ts in [('earliest',stamp('2025-01')+H),('right',T0-H)]:
        add('insufficient_'+field,[time(-36)],None,'outside',known_net=up)
        cases[-1]['book'][field]=ts
    return cases


def repeated_losses():
    losing=[event(-720+6*i,'stop',-719+6*i,.85) for i in range(48)]
    return {'1':block(1,losing)}


if __name__=='__main__':
    check_runtime()
    save('Fixtures.json',{'clocks':clocks(),'score':scores(),'denials':repeated_losses()})
    path=HERE/'FixtureReceipt.json'
    save('FixtureReceipt.json',dict(task='PIP-202',utc=read(path)['utc'] if path.exists() else datetime.now(UTC).isoformat(),
        sha256={f:digest(HERE/f) for f in ['Plan.md','fixtures.py','Fixtures.json','../Freeze.json','../Plan.md']}))
    print(len(clocks()),'clock cases;',len(scores()),'score cases; repeated stops',len(repeated_losses()['1']['events']))
