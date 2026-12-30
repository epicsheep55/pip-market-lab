"""Offline arithmetic and chronology for invented or owner-vetted minimum-lot examples.

There is no observation client, account lookup or authority to trade.
Clock fields are decimal seconds relative to the assigned sequence start.
The caller must already have checked any source identity, HTTP metadata,
watch-only eligibility, rate and permission status. No result here verifies
those conditions. Only anonymous, named asset labels enter this calculator.
"""
from fractions import Fraction as Q
from decimal import Decimal
from math import floor,ceil
from statistics import mean,median
from collections import Counter

SCHEDULE=('RAY','JUP','PYTH','JUP','RAY','PYTH','PYTH','RAY','JUP','PYTH','JUP','RAY')
DENOM=620000
MARK=Q(6129,100000)       # micro-USDC per lamport at 61.29 USDC / SOL
FEE_CHOICES=(5000,50000)
RESERVES=(0,767350,1521825,754475,1508950)
PLAN_SHA256='910c60da8c8c0c9bc42bbea275cfe8f4210da4f286a6b785fb04c098cbc02769'
FIXED_EXIT=50000
SCREEN_LIMIT=820000
MIN_ENTRY=420000
PRIOR_RESERVE=5000000
OUT_CAP=Q(97,100)*DENOM

def need(value,message):
    if not value:raise ValueError(message)

def integer(x):
    need(type(x)is int and x>0,'positive integer required')
    return x

def exact(x):
    need(type(x)in (int,Decimal,Q,str),'decimal value required')
    if type(x)is str:
        need(0<len(x)<=70 and x.strip()==x,'decimal format')
        x=Decimal(x)
    if type(x)is Decimal:
        need(x.is_finite() and -100<=x.as_tuple().exponent<=100,'decimal range')
    return Q(x)

def accepted_interval(expected):
    """Raw positive output atoms for a given expected output E.
    This is a measurement of tolerated rounding only. Never replace the
    actually returned minimum with a more favorable member of this interval.
    """
    x=integer(expected)
    lo=max(1,ceil(Q(397*x,400)),ceil(Q(4963*x,5000)-1))
    hi=min(x,floor(Q(4963*x,5000)+1))
    need(lo<=hi,'no accepted integer')
    return lo,hi

def expected_bounds(required):
    """Algebraic inverse. Compares the expected output and accepted minima.
    No request is made. This bound is on possible response values only.
    """
    t=integer(required)
    possible=max(t,ceil(Q(5000*(t-1),4963)))
    certain=max(t,min(floor(Q(5000*t,4963))+1,floor(Q(400*(t-1),397))+1))
    need(accepted_interval(possible)[1]>=t and accepted_interval(certain)[0]>=t,'inverse')
    if possible>1:need(accepted_interval(possible-1)[1]<t,'possible predecessor')
    if certain>1:need(accepted_interval(certain-1)[0]<t,'certain predecessor')
    return dict(any_accepted_minimum_can_reach=possible,every_accepted_minimum_reaches=certain)

def terms(fee,deposit):
    need(type(fee)is type(deposit)is int and fee in FEE_CHOICES and deposit in RESERVES,'case')
    F,L,E=MARK*fee,MARK*deposit,MARK*FIXED_EXIT
    opening=DENOM+F+L
    prior=MIN_ENTRY+(PRIOR_RESERVE+FIXED_EXIT)*MARK
    resale95=Q(19,20)*DENOM+F+E
    boundary85=Q(17,20)*opening+E
    clear85=floor(boundary85)+1 if OUT_CAP>boundary85 else None
    minimum=None if clear85 is None else max(ceil(resale95),clear85)
    bill=DENOM+2*F+L
    win=floor(bill)+1
    return dict(fee_lamports_each=fee,withheld_lamports=deposit,setup_micro=L,
        entry_fee_micro=F,economic_fees_micro=2*F,screen_exit_fee_micro=E,opening_micro=opening,
        prior_screen_micro=prior,prior_and_ticket_fit=prior<=SCREEN_LIMIT and opening<=SCREEN_LIMIT,
        resale95_min=ceil(resale95),stop85_basis=boundary85,
        stop85_margin_supremum=OUT_CAP-boundary85,stop85_min=clear85,
        immediate_min_for_both=minimum,all_in=bill,nonnegative_receipt=ceil(bill),
        first_positive_receipt=win,**expected_bounds(win))

def use_case(fee,deposit,immediate=None,later=None):
    """Absolute cash changes at either hypothetical exit, in micro-USDC.
    Both columns refer to the same lot. They cannot be added as two sales.
    """
    t=terms(fee,deposit)
    for y in (immediate,later):
        if y is not None:integer(y)
    t.update(now_micro=None if immediate is None else immediate-t['all_in'],
             late_micro=None if later is None else later-t['all_in'])
    if immediate is None:
        t.update(resale95=None,stop85_upper_allows=None,screen=None)
    else:
        resale=immediate>=t['resale95_min']
        potential=min(immediate,OUT_CAP)>t['stop85_basis']
        t.update(resale95=resale,stop85_upper_allows=potential,
                 screen=resale and potential and t['prior_and_ticket_fit'])
    # An independent current stop mark is never inferred from this bound.
    return t

def quote(row,index,which,lot=None):
    """Caller-vetted, decimal-text summary. No wallet or provider fields."""
    need(type(row)is dict and set(row)=={'asset','seq','leg','input','expected','minimum','impact_pp','sent','end','label'},'quote shape')
    need(type(row['seq'])is int and row['seq']==index and row['asset']==SCHEDULE[index],'slot or asset')
    need(row['leg']==which and type(row['label'])is str and row['label'],'leg identity')
    U=integer(row['input'])
    need(U==(DENOM if which=='buy'else lot),'amount')
    x=integer(row['expected'])
    y=integer(row['minimum'])
    lo,hi=accepted_interval(x)
    need(lo<=y<=hi,'minimum')
    need(abs(exact(row['impact_pp']))<=1,'impact')
    a,b=exact(row['sent']),exact(row['end'])
    t0=3780 if which=='later' else 2580
    need(t0<=a<=b<t0+120 and b-a<=5,'time')
    return dict(expected=x,minimum=y,sent=a,end=b,lower=lo,upper=hi,label=row['label'])

def assess(index,buy=None,immediate=None,later=None):
    """Reject inconsistent input. Absent roles are explicit unknowns."""
    need(type(index)is int and 0<=index<12,'sequence')
    blank=dict(index=index,block=index//2,asset=SCHEDULE[index],buy=False,
        immediate=False,later=False,paired=False,timing_pp=None,minimum_timing_low=None,
        minimum_timing_high=None,cash_change=None,paired_cash_change=None,
        primary_expected_change=None,primary_now_change=None,same_label=None,
        lag_seconds=None,scenarios=[],original_quantity=None)
    if buy is None:
        need(immediate is None and later is None,'unmatched lot')
        return blank
    opening=quote(buy,index,'buy')
    lot=opening['minimum']
    blank.update(buy=True,original_quantity=lot)
    start=end=None
    if immediate is not None:
        start=quote(immediate,index,'immediate',lot)
        need(start['sent']-opening['end']>=3 and start['end']-opening['sent']<=18,'immediate clock')
        blank['immediate']=True
    if later is not None:
        end=quote(later,index,'later',lot)
        need(end['sent']-(start or opening)['end']>=3,'cooldown')
        blank['later']=True
    a=start['minimum'] if start else None
    b=end['minimum'] if end else None
    panel=[use_case(f,d,a,b)for f in FEE_CHOICES for d in RESERVES]
    primary=next(r for r in panel if r['fee_lamports_each']==50000 and r['withheld_lamports']==0)
    blank.update(scenarios=panel,cash_change=primary['late_micro'],primary_now_change=primary['now_micro'])
    if end:blank.update(primary_expected_change=end['expected']-primary['all_in'])
    if start and end:
        elapsed=end['end']-start['end']
        need(1080<=elapsed<=1320,'response lag')
        move=Q(100*(b-a),DENOM)
        low=Q(100*(end['lower']-start['upper']),DENOM)
        high=Q(100*(end['upper']-start['lower']),DENOM)
        need(low<=move<=high,'rounding interval')
        blank.update(paired=True,timing_pp=move,lag_seconds=elapsed,same_label=start['label']==end['label'],
                     paired_cash_change=primary['late_micro'],minimum_timing_low=low,minimum_timing_high=high)
    return blank

def statistic(series):
    x=[v for v in series if v is not None]
    return dict(count=len(x),positive=sum(v>0 for v in x),flat=x.count(0),
                mean=mean(x) if x else None,median=median(x) if x else None,
                without_best=mean(sorted(x)[:-1]) if len(x)>1 else None)

def summarize(rows):
    need([r['index']for r in rows]==list(range(12)),'full schedule required')
    for r in rows:
        need(r['asset']==SCHEDULE[r['index']] and r['block']==r['index']//2,'rotation')
    good=[r for r in rows if r['paired']]
    return dict(planned=12,coverage={k:sum(r[k]for r in rows)for k in ('buy','immediate','later','paired')},
        paired_tokens=dict(Counter(r['asset']for r in good)),paired_blocks=dict(Counter(r['block']for r in good)),
        timing_pp=statistic(r['timing_pp']for r in rows),cash_micro=statistic(r['cash_change']for r in rows),
        paired_cash_micro=statistic(r['paired_cash_change']for r in rows),
        strictly_positive_across_rounding=sum(r['minimum_timing_low']>0 for r in good))
