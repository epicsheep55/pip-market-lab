"""Offline PIP route challenge. Public study texts and invented edge cases only."""
import json
import hashlib
import sys
from dataclasses import dataclass, replace
from decimal import Decimal as D
from fractions import Fraction as Q
from math import ceil, floor
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
ARCH = LAB.parent / 'pip-leap/architecture'
P = 620_000
SOL = Q(6129,100)
R = 754_475
RATE = SOL / 1000  # microdollars per lamport
CAP = 800_000
SCENARIOS = [('low',5000,1),('reference',50000,1),('fee_stress',100000,1),
             ('combined_stress',100000,Q(995,1000))]


def sha(p):
    assert p.is_file() and p.resolve()==p and p.suffix in ('.py','.md')
    return hashlib.sha256(p.read_bytes()).hexdigest()


def sources():
    paths = [ARCH/n for n in ('depth/Depth.md','holding/Study.md','pathchoice/Plan.md',
             'ranges/Plan.md','sizing_pairs/Method.md','small_quotes/Plan.md','field/Charges.md')]
    paths += [LAB/n for n in ('teams/onchain/quotes/README.md','teams/onchain/README.md',
             'teams/fee_tests/Plan.md','teams/fee_tests/README.md','teams/storage_dates/README.md',
             'teams/venue_fit/README.md','quote_lots/Plan.md','first_cost/Plan.md')]
    return {p.relative_to(LAB.parent).as_posix(): sha(p) for p in paths}


def exact(q):
    z=Q(q)
    return format(D(z.numerator)/D(z.denominator),'f')


def row(name,n,rate,d):
    fee = n * RATE
    held = d * RATE
    open_cost = P+fee+held
    all_in = open_cost+fee
    # All dollar numerators below in millionths. A lower conversion affects proceeds only.
    fee_floor = (P+2*fee)/rate
    cash_floor = all_in/rate
    first_equal_or_better = [ceil(x) for x in (fee_floor, cash_floor)]
    first_strict = [floor(x)+1 for x in (fee_floor, cash_floor)]
    # Separate decimal reconstruction in dollars. Do not chain the rounded screen to proceeds.
    dollar_fee = D(n)/D('1e9')*D('61.29')
    dollar_deposit = D(d)/D('1e9')*D('61.29')
    dollar_rate = D('0.995') if name=='combined_stress' else D(1)
    for j,dep in enumerate((0,dollar_deposit)):
        def delta(y):
            return D(y)/D('1e6')*dollar_rate-D('0.62')-2*dollar_fee-dep
        lo,hi=first_equal_or_better[j],first_strict[j]
        assert delta(lo-1)<0<=delta(lo)
        assert delta(hi-1)<=0<delta(hi)
    assert 420_000+(5_000_000+max(n,50_000))*RATE<=CAP
    assert open_cost<=all_in<=CAP and 10_000_000-d-n>=1_150_000+n
    return dict(profile=name,lamports_each=n,deposit_lamports=d,payout_usd=exact(rate),
                entry_usd=exact(open_cost/1_000_000),cash_reserved_usd=exact(all_in/1_000_000),
                minimum_economic=first_equal_or_better[0],positive_economic=first_strict[0],
                minimum_liquid=first_equal_or_better[1],positive_liquid=first_strict[1],
                liquid_threshold_pct_over_principal=round(float((cash_floor/P-1)*100),6))


def screen(d):
    f = 50_000*RATE
    q = Q(95,100)*P
    stop = Q(85,100)*(P+f+d*RATE)+f
    first = floor(stop)+1
    assert first-1<=stop<first<=P*Q(97,100)
    assert ceil(q+f*2)==595_129 and ceil(q+ceil(f/100)*200)==595_200
    return {'new_lamports':d,'first_mark_microdollars':first,'immediate_exact':ceil(q+2*f),
            'immediate_rounded':ceil(q+ceil(f/100)*200)}


@dataclass(frozen=True)
class Leg:
    """Fictional relative integers. Clock is seconds after the planned start."""
    before: int
    after: int
    origin: int | None
    seq: int
    pair: str
    amount: int
    expected: int
    minimum: int
    pool: str='A'
    direct: bool=True
    impact_bps: int=1
    established: bool=True


def lot_ok(x):
    return all(type(k) is int and k>0 for k in (x.amount,x.expected,x.minimum)) and (
        0<x.minimum<=x.expected and abs(10_000*x.minimum-9926*x.expected)<=10_000 and
        x.minimum*10_000>=9925*x.expected)


def class_only(legs):
    """Synthetic rejection examples. No parser, transport, pool lookup or participant data."""
    if len(legs)!=3 or any(x is None for x in legs):return 'absent'
    a,b,c=legs
    if any(x.pool!='A' or x.direct is not True or x.established is not True for x in legs):return 'route'
    if [x.pair for x in legs]!=['USDC-X','X-USDC','X-USDC']:return 'direction'
    if not all(lot_ok(x) for x in legs):return 'bound'
    if a.amount!=P or b.amount!=a.minimum or c.amount!=a.minimum:return 'quantity'
    if any(type(x.impact_bps) is not int or abs(x.impact_bps)>100 for x in legs):return 'impact'
    if any(x.origin is None or not 0<=x.after-x.origin<=5 or not 0<x.after-x.before<=5 for x in legs):return 'stale'
    if not (0<=a.before<a.after<=b.before-3<b.after<60 and b.after-a.before<=18
            and 3600<=c.before<c.after<3660 and 3540<=c.after-b.after<=3660
            and 3540<=c.origin-b.origin<=3660
            and a.origin<=b.origin<c.origin and a.seq<=b.seq<c.seq):return 'clock'
    return 'comparable'


def controls():
    a=Leg(2,4,3,1,'USDC-X',620000,500000,496300)
    b=Leg(8,10,9,2,'X-USDC',496300,610000,605486)
    c=Leg(3608,3610,3609,3,'X-USDC',496300,635000,630301)
    cases=[
        ('matched',(a,b,c),'comparable'),
        ('expected_instead_of_minimum',(a,b,replace(c,amount=a.expected)),'quantity'),
        ('one_atom_short',(a,b,replace(c,amount=a.minimum-1)),'quantity'),
        ('different_pool_same_venue',(a,b,replace(c,pool='B')),'route'),
        ('split_or_bridge',(a,replace(b,direct=False),c),'route'),
        ('unverified_venue',(replace(a,established=False),b,c),'route'),
        ('early_absent',(a,None,c),'absent'),
        ('late_absent',(a,b,None),'absent'),
        ('missing_time',(a,b,replace(c,origin=None)),'stale'),
        ('cached',(a,b,replace(c,origin=9)),'stale'),
        ('nonincreasing_slot',(a,b,replace(c,seq=2)),'clock'),
        ('right_endpoint',(a,b,replace(c,before=3658,after=3660,origin=3659)),'clock'),
        ('elapsed_18s',(a,replace(b,before=18,after=20,origin=19),c),'comparable'),
        ('elapsed_19s',(a,replace(b,before=19,after=21,origin=20),c),'clock'),
        ('wrong_direction',(a,b,replace(c,pair='USDC-X')),'direction'),
        ('false_zero',(a,b,replace(c,minimum=0)),'bound'),
        ('float_amount',(a,b,replace(c,amount=float(c.amount))),'bound'),
        ('unexplained_minimum',(a,b,replace(c,minimum=c.expected)),'bound'),
        ('adverse_impact',(a,b,replace(c,impact_bps=-101)),'impact'),
        ('impact_limit',(a,b,replace(c,impact_bps=-100)),'comparable')]
    results={name:class_only(rows) for name,rows,_ in cases}
    assert results=={name:expected for name,_,expected in cases}
    assert c.minimum>b.minimum and c.minimum>P+100_000*RATE
    assert c.minimum<P+(100_000+R)*RATE
    assert 610_000>605_486 and 610_000<P+100_000*RATE
    return results


def run():
    assert __debug__ and sys.version_info[:2]==(3,12)
    assert R==(165+128)*2575
    assert (5_000_000+50_000)*Q(80,1000)+420_000>CAP
    assert P+2*50_000*RATE==626_129
    assert 608_409-P-2*50_000*RATE==-17_720
    return dict(kind='Paper sensitivities and fictional controls only',source_sha256=sources(),
            checker_sha256=sha(HERE/'check.py'),protocol_sha256=sha(HERE/'README.md'),
            fee_rows=[row(tag,fee,rate,d) for tag,fee,rate in SCENARIOS for d in (0,R)],
            thresholds_unit='whole micro-USDC',screens=[screen(d) for d in (0,R)],
            synthetic_expectations=controls())


if __name__=='__main__':
    obj=run()
    evidence=(json.dumps(obj,sort_keys=True,indent=2)+'\n').encode()
    path=HERE/'Evidence.json'
    if sys.argv[1:]==['--record']:
        with path.open('xb') as stream:stream.write(evidence)
    else:assert len(sys.argv)==1
    assert path.read_bytes()==evidence
    print('PASS',len(obj['fee_rows']),'cost cases,',len(obj['synthetic_expectations']),
          'synthetic cases,',len(obj['source_sha256']),'past sources,',hashlib.sha256(evidence).hexdigest())
