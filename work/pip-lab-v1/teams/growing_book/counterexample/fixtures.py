"""Exercise the frozen selector, dynamic sizing and cash controls on invented histories."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from calendar_check import *
from copy import deepcopy
import inspect
sys.path.insert(0,str(LEAD))
import portfolio as model

A='2026-01'
B='2026-02'
C='2026-03'
T=month_start(B)
P=Counter()

def check(tag,c):
    require(c,tag)
    P[tag]+=1

def event(hour,kind='time',seen=None,ratio=1,symbol='AAA'):
    t=T+hour*H
    observed=t+13*H if seen is None else T+seen*H
    if kind in ('no_entry','unpriced'):
        ratio=None
    return dict(decision=t,entry=t+H,observed=observed,kind=kind,symbol=symbol,native=620000,
                ratio=ratio,net=archived_change(620_000,ratio,'standard') if ratio is not None else None)

def sample(entries,roles=None,cost='standard',sizing='Growth'):
    tables={f'g/p/{i:02}':dict(events=entries.get(i,[]),earliest=month_start(A),right=month_start(C)) for i in ROLES}
    data=dict(calendars=tables,controls={'g/p':dict(left=A,right=C)})
    return model.simulate(data,'g','p',roles if roles is not None else {A:1,B:2},'Monthly',sizing,cost)

def thresholds():
    for cents in range(1,251):
        threshold=(cents*10_000*400+30)//31
        for dx in (-1,0,1):
            balance=threshold+dx
            amount=(cents-int(dx<0))*10_000
            check('growth_cent_transition',model.ticket(balance,'Growth')==amount)
            for case,(_,fee) in TERMS.items():
                result=model.admission(balance,balance,'Growth',case)
                check('growth_min_and_limit',result==('minimum' if cents-int(dx<0)<42 else 'allow',amount))
    for cost,(_,fee) in TERMS.items():
        for b in (-1,0,1):
            for c in (-1,0,1):
                outlay=620_000+2*fee
                check('flat_limit_and_free_cash',model.admission(10*outlay+b,outlay+c,'Flat',cost)==
                    ('allow' if b>=0 and c>=0 else 'limit',620_000))
                check('growth_free_cash',model.admission(START,outlay+c,'Growth',cost)==
                    ('allow' if c>=0 else 'limit',620_000))
        check('growth_no_legacy_cap',model.admission(16_000_000,16_000_000,'Growth',cost)==('allow',1_240_000))

def clock_boundaries():
    def score(entries,cut=T):
        return model.score({'earliest':month_start(A)-48*H,'right':month_start(C),
                            'events':entries},month_start(A),cut)
    for kind in ('time','stop','unpriced','no_entry'):
        for dt in (-2,-1,0,+1):
            # Calendar outcomes are independent of the current decision when the bar is not yet complete.
            item=event(-6,kind,dt,.85)
            result=score([item])
            check('strict_full_hour',result['pending']==int(dt>=-1) and result['boundary']==int(dt==-1))
            if dt>=-1:
                check('late_is_unknown',result['score']==0 and result['gap'] is None and result['closed']==0)
            elif kind=='unpriced':
                check('known_gap_invalid',result['status']=='missing' and result['score'] is None)
            elif kind=='no_entry':
                check('canceled_is_not_gap',result['score']==0 and result['no_entry']==1)
            else:
                check('previous_settlement',result['score']==item['net'] and result['closed']==1)
    for y in (-1,0,1):
        # An earlier-month settlement cannot be shifted into the next interval.
        t=month_start(A)+y*H
        item=event(-31*24-6,'stop',-31*24+y,.85)
        q=score([item])
        check('prior_start_known_in_month',q['closed']==int(t>=month_start(A)) and q['earlier_opens']==q['closed'])
    for v in (-1,0,1):
        scores={8:{'score':v},4:{'score':v},1:{'score':None},2:{'score':-123}}
        check('strict_winner_and_tie',model.winner(scores)==(4 if v>0 else 0))
    for side in ('earliest','right'):
        book=dict(earliest=month_start(A),right=T,events=[event(-36,'time',-11,2)])
        book[side]+=H if side=='earliest' else -H
        check('full_previous_month',model.score(book,month_start(A),T)['score'] is None)

def accounts():
    for cost,(_,fee) in TERMS.items():
        for sizing in SIZES:
            # Role 1 stops in the precise decision hour of role 2. That opportunity is lost.
            e1=event(-6,'stop',0,.85)
            e2=event(0,'stop',3,.85,'BBB')
            e3=event(6,'time',19,1.2,'CCC')
            summary,orders,reviews=sample({1:[e1],2:[e2,e3]},cost=cost,sizing=sizing)
            at={r['decision']:r for r in reviews}
            check('sale_hour_still_busy',at[T]['action']=='overlap' and at[T]['held_role']==1 and
                  at[T+6*H]['action']=='bought' and [o['symbol'] for o in orders]==['AAA','CCC'])
            check('no_implicit_reset',orders[1]['settled_before']==START+orders[0]['net'] and
                  orders[1]['stake']==requested(START+orders[0]['net'],sizing))
            check('sale_day_role_preserved',orders[0]['role']==1 and summary['months'][0]['open_at_end']==1
                  and summary['months'][0]['net']==0 and summary['months'][1]['sales']==2)
            # Cash months do not close a position.
            carry,orders,_=sample({1:[event(-6,'time',7,1.08)]},{A:1,B:0},cost,sizing)
            check('cash_still_settles',carry['months'][1]['role']==0 and carry['months'][1]['net']==orders[0]['net'] and
                  carry['months'][1]['purchases']==0 and carry['months'][1]['from_prior_month']==1)
            idle,nothing,_=sample({}, {A:0,B:0},cost,sizing)
            check('all_cash',not nothing and idle['final']==START and idle['net']==0 and idle['paid']==0)
            empty,_,_=sample({1:[event(-6,'no_entry',-5)]},cost=cost,sizing=sizing)
            check('canceled_entry_unfunded',empty['complete'] and empty['final']==START and empty['actions']['no_entry']==1)
            missing,orders,reviews=sample({1:[event(-6,'unpriced',3)],2:[e2,e3]},cost=cost,sizing=sizing)
            check('purchased_gap',missing['purchases']==1 and missing['sales']==0 and missing['net'] is None and
                  missing['available']==START-620_000-fee and missing['outside_after_reserve']==START-620_000-2*fee
                  and missing['unresolved']['kind']=='open_position')
            check('gap_not_backdated',missing['months'][0]['net']==0 and missing['months'][1]['net'] is None and
                  next(r for r in reviews if r['decision']==T)['action']=='overlap' and
                  next(r for r in reviews if r['decision']==T+6*H)['action']=='halted')
            # The missing source is first needed after the carried lot closes, not before.
            short={1:[event(-6,'stop',6,.85)],2:[event(-60,'unpriced',-52)]}
            censored,orders,reviews=sample(short,cost=cost,sizing=sizing)
            check('source_loss_distinct',censored['net'] is None and censored['missing']==0 and
                  censored['source_censored']==1 and censored['unresolved']['time']==T+12*H and
                  censored['unresolved']['kind']=='source_censored' and len(orders)==1 and
                  censored['available']==START+orders[0]['net'])
            # The choice and ticket at a given time are identical even if all later proceeds change.
            first=[]
            for ratio in (.5,1.5):
                _,records,_=sample({1:[event(-6,'stop' if ratio<1 else 'time',7,ratio)]},cost=cost,sizing=sizing)
                first.append(tuple(records[0][k] for k in ('decision','entry','symbol','stake','debit','available_open')))
            check('future_pnl_cannot_change_ticket',first[0]==first[1])

def mutate_real():
    arc=json.loads(read(LEAD/'Calendars.json',CALENDAR))
    ours=json.loads(read(HERE/'Clock.json',CLOCK))
    for key,months in ours['months'].items():
        g,p=key.split('/')
        roles,scores=model.selection(arc,g,p)
        for m,detail in months.items():
            cutoff=month_start(m)
            left=month_start(move(m,-1))
            require(roles[m]==(detail['choices']['strict'] or 0))
            for scenario in (-99_000_000,99_000_000):
                scores={}
                for i in ROLES:
                    book=arc['calendars'][f"{g}/{detail['phase']}/{i:02}"]
                    changes=[dict(e,net=scenario,kind='time') if e['observed']+H>=cutoff else e for e in book['events']]
                    scores[i]=model.score(dict(book,events=changes),left,cutoff)
                    check('real_future_edit',scores[i]['score']==detail['scores']['strict'][str(i)])
                check('real_monthly_choice',model.winner(scores)==roles[m])

if __name__=='__main__':
    require(model.PLAN==DESIGN and model.COVERAGE==COVERAGE and model.CALENDARS==CALENDAR)
    thresholds()
    clock_boundaries()
    accounts()
    mutate_real()
    names=('score','winner','ticket','admission','selection','simulate','event_index','monthly','active_roles')
    report=dict(method=fingerprint(HERE/'fixtures.py'),checks=dict(P),total=sum(P.values()),
                design=DESIGN,cutoff=BOUNDARY,coverage=COVERAGE,calendar=CALENDAR,
                functions={s:sha256(inspect.getsource(getattr(model,s)).encode()).hexdigest() for s in names})
    print(write('Fixtures.json',report))
    print(report['total'],report['checks'])
