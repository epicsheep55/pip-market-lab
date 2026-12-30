"""PIP-80 pure validators. No input readers, external modules or service access."""
from collections import Counter
from fractions import Fraction as F
from math import ceil, floor


ASSETS=('JUP','RAY','PYTH','WSOL')
CASES=('reference','low','high','stress')
PATHS=('direct','bridge')
SCALE=100_000_000_000
BASE=F(31,50)
PRICE=F(6129,100)
NETWORK=dict(reference=50000,low=5000,high=100000,stress=100000)
SHORT={'unpriced','overrun','stopped'}
REJECTED={'shape','units','terms','impact','quantity','asset','fee','minimum','other_path',
          'other_pool','clock','no_offer','denied','timeout','transport','http'}


def ensure(truth,message):
    if not truth:
        raise ValueError('PIP-80 '+message)


def positive(x):
    return type(x) is int and 0<x<2**64


def exact(dollars):
    scaled=dollars*SCALE
    ensure(scaled.denominator==1,'fractional result unit')
    return scaled.numerator


def costs(case,accounts):
    ensure(type(case) is str and case in CASES,'cost case')
    ensure(type(accounts) is int and 0<=accounts<=2,'account count')
    network=PRICE*NETWORK[case]/1_000_000_000
    held=PRICE*(165+128)*2575*accounts/1_000_000_000
    debit=BASE+network+held
    sale_unit=F(199,200_000_000) if case=='stress' else F(1,1_000_000)
    return debit,network,sale_unit


def thresholds(case,accounts):
    """Smallest raw reverse amounts that clear each condition, including strict ties."""
    opening,fee,unit=costs(case,accounts)
    stop=F(17,20)*opening
    mark=F(97,100)*BASE-fee
    return dict(opening=exact(opening),network=exact(fee),sale_unit=exact(unit),
        threshold=floor((opening+fee)/unit)+1,
        floor95=ceil((F(19,20)*BASE+2*fee)/unit),
        opening85=floor((stop+fee)/unit)+1 if mark>stop else None)


def bounds(now,late,case,accounts):
    """All dollar amounts returned in 1e-11 USD. Threshold is raw micro-USDC."""
    ensure(positive(now) and positive(late),'sale amount')
    opening,fee,unit=costs(case,accounts)
    initial=now*unit-fee-opening
    later=late*unit-fee-opening
    cap80=opening<=F(4,5)
    cap82=opening<=F(41,50)
    reverse=(now*unit-2*fee)/BASE>=F(19,20)
    stop=F(17,20)*opening+fee
    strict=now*unit>stop and F(97,100)*BASE>stop
    return dict(initial=exact(initial),later=exact(later),difference=exact((late-now)*unit),
                cap80=cap80,cap82=cap82,floor95=reverse,opening85=strict,
                illustrative=cap80 and strict and reverse,threshold=floor((opening+fee)/unit)+1)


def quote_valid(q):
    """Check the parsed quote contract only. Failed requests are evidence of absence."""
    ensure(type(q) is dict and type(q.get('status')) is str,'quote schema')
    status=q['status']
    if status in SHORT:
        ensure(set(q)=={'status'},'short failure fields')
        return False
    ensure(status=='ok' or status in REJECTED,'status')
    fields={'in_qty','sent','got','status'}
    if status=='ok':
        fields.update(('server','expected','minimum','path'))
    ensure(set(q)==fields,'quote fields')
    ensure(all(positive(q[k]) for k in ('in_qty','sent','got')) and q['sent']<=q['got'],'receipt time')
    if status!='ok':
        return False
    ensure(q['path'] in PATHS and all(positive(q[k]) for k in ('server','expected','minimum')),'quote amounts')
    # floor(397 * output / 400) by interval membership, no floating-point rounding.
    ensure(400*q['minimum']<=397*q['expected']<400*(q['minimum']+1),'guaranteed minimum')
    stamp=q['server']
    ensure(stamp%1000==0 and q['got']-q['sent']<=5500 and
           stamp>=max(q['sent']-5000,q['got']-8000) and stamp<=q['got']+1000,'HTTP clock')
    return True


def measure(first,reverse,later):
    """First missing or failed requirement. Time differences use receipts only."""
    for leg,quote in (('buy',first),('immediate',reverse),('later',later)):
        if quote is None:
            return 'start_missing' if leg=='buy' else leg+'_missing'
        if not quote_valid(quote):
            return leg+'_'+quote['status']
        if leg=='buy':
            continue
        if quote['path']!=first['path']:
            return leg+'_route_change'
        if first['in_qty']!=620000 or quote['in_qty']!=first['minimum']:
            return leg+'_wrong_amount'
        a,b=(0,20000) if leg=='immediate' else (3510000,3690000)
        if not first['got']+a<=quote['got']<=first['got']+b:
            return leg+'_clock'
    return first['path']


def classify(observation):
    ensure(type(observation) is dict and set(observation)=={'asset','block','buy','immediate','later'},
           'observation fields')
    label,block=observation['asset'],observation['block']
    ensure(type(label) is str and label in ASSETS and type(block) is int and 0<=block<10,'planned index')
    quotes=[observation[k] for k in ('buy','immediate','later')]
    for item in quotes:
        if item is not None and quote_valid(item):
            ensure(label!='WSOL' or item['path']=='direct','control cannot bridge through itself')
    return measure(*quotes)


def names(path):
    return [(case,n) for case in CASES for n in range(3 if path=='bridge' else 2)]


def project(observation):
    code=classify(observation)
    values={}
    if code in PATHS:
        now=observation['immediate']['minimum']
        late=observation['later']['minimum']
        values={f'{case}_{n}':bounds(now,late,case,n) for case,n in names(code)}
    return dict(asset=observation['asset'],block=observation['block'],code=code,cells=values)


def project_all(observations):
    ensure(type(observations) is list and len(observations) in (20,40),'planned rows')
    projected=[project(row) for row in observations]
    keys={(x['block'],x['asset']) for x in projected}
    expected={(i,label) for i in range(len(observations)//4) for label in ASSETS}
    ensure(keys==expected,'duplicate or absent planned row')
    return projected


def equal(expected,got):
    ensure(type(got) is type(expected),'value type')
    if type(expected) is dict:
        ensure(set(expected)==set(got),'object fields')
        for field in expected:
            equal(expected[field],got[field])
    elif type(expected) is list:
        ensure(len(expected)==len(got),'row count')
        for a,b in zip(expected,got):
            equal(a,b)
    else:
        ensure(expected==got,'result mismatch')


def verify(observations,projections):
    """Compare every field in matching input order, return True or raise ValueError."""
    equal(project_all(observations),projections)
    return True


def distribution(values):
    """Remove exactly one strongest strictly positive observation when one exists."""
    n=len(values)
    positive_count=sum(v>0 for v in values)
    drop=max(values) if positive_count else None
    kept=n-int(drop is not None)
    return dict(n=n,positive=positive_count,zero=values.count(0),negative=sum(v<0 for v in values),
                total=sum(values) if n else None,maximum=max(values,default=None),
                minimum=min(values,default=None),removed=drop,remaining=kept,
                remaining_positive=positive_count-int(drop is not None),
                remaining_total=sum(values)-(drop or 0) if kept else None)


def cell_summary(rows):
    marginals={k:distribution([r[k] for r in rows]) for k in ('initial','later','difference')}
    transitions=dict(both=0,immediate_only=0,later_only=0,neither=0)
    for r in rows:
        transition=('neither','later_only','immediate_only','both')[2*(r['initial']>0)+(r['later']>0)]
        transitions[transition]+=1
    passes={k:sum(r[k] for r in rows) for k in ('floor95','opening85','cap80','cap82','illustrative')}
    passes['illustrative82']=sum(r['floor95'] and r['opening85'] and r['cap82'] for r in rows)
    return dict(paired=len(rows),margins=marginals,transitions=transitions,passes=passes,
                illustrative_later=distribution([r['later'] for r in rows if r['illustrative']]))


def group(rows,control):
    groups={}
    for path in ('direct',) if control else PATHS:
        paired=[x for x in rows if x['code']==path]
        cells={}
        for case,n in names(path):
            name=f'{case}_{n}'
            cells[name]=cell_summary([x['cells'][name] for x in paired])
            cells[name]['thresholds']=thresholds(case,n)
        groups[path]=dict(paired=len(paired),costs=cells)
    return dict(planned=len(rows),receipt_codes=dict(sorted(Counter(x['code'] for x in rows).items())),
                authenticated_chain_observations=0,paths=groups)


def summarize(observations):
    """Keep simultaneous markets, repeated pools, path alternatives and control separate."""
    projected=project_all(observations)
    def period(rows):
        baskets={asset:group([q for q in rows if q['asset']==asset],asset=='WSOL') for asset in ASSETS}
        return dict(main=group([q for q in rows if q['asset']!='WSOL'],False),by_asset=baskets)
    result={'first_five':period([q for q in projected if q['block']<5])}
    if len(projected)==40:
        result['last_five']=period([q for q in projected if q['block']>=5])
        result['all_ten']=period(projected)
    return result
