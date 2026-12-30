"""Anonymous, strictly local market projections. No network imports or entrypoints."""
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
import json
import runpy

P=Path(__file__).resolve().parent
N=10**9
SLOTS={'First':(1798651140*N,1798651200*N),'Second':(1798652100*N,1798652340*N)}
MAX_LEVELS=32
PROBES=(8,40000)
BUDGETS=(10,100)
FEES=(60,120)
MODES=('top','depth')


def require(cond,reason):
    if not cond:
        raise ValueError(reason)


def pinned(path,pin):
    require(sha256(path.read_bytes()).hexdigest()==pin,'prior_changed')
    return runpy.run_path(str(path))


# Reuse only prior generic arithmetic, rule validation and receipt parsing.
V=pinned(P.parent/'evidence.py','a9dcce43aeb4d727933c2a9e831b9588ece906422c8514008b5d6ec5276e9bbb')
MARKETS=V['MARKETS']
positive=V['positive']
int64=V['int64']
ENTRY=pinned(P.parent/'stop_gap/forward.py','ca27a28f20ae9e8e07f73cbf3f8ed8afb931f297fac87b3b1402bbb8b8854bdf')['evaluate']


def read(path,pin=None):
    body=(P/path).read_bytes()
    if pin:
        require(sha256(body).hexdigest()==pin,'changed_file')
    return V['decode'](body)


def encode(value):
    return (json.dumps(value,sort_keys=True,allow_nan=False,separators=(',',':'))+'\n').encode('ascii')


def fixed_cents(n):
    require(type(n) is int,'cent_type')
    sign='-' if n<0 else ''
    q,r=divmod(abs(n),100)
    return f'{sign}{q}.{r:02d}'


def cents(s):
    n=F(s)*100
    require(n.denominator==1,'fractional_cent')
    return n.numerator


def clip(bids,*,step,largest):
    """Preserve no depth beyond this comparison's earlier needs, with a 32-level cap."""
    require(type(bids) is list and bids,'no_book')
    lot=positive(step)
    demand=F(largest)
    require(demand>=0 and demand%lot==0,'demand')
    retained=[]
    covered=F(0)
    prior=reference=None
    excluded=None
    why='provided_end'
    for item in bids:
        require(type(item) is list and len(item)==2,'bid_shape')
        price,size=map(positive,item)
        require(prior is None or price<prior,'bid_order')
        prior=price
        if reference is None:
            reference=price
        if 100*price<99*reference:
            excluded=item[0]
            why='impact_limit'
            break
        retained.append(list(item))
        covered+=(size//lot)*lot
        if len(retained)>=2 and covered>=demand:
            why='coverage'
            break
        if len(retained)>=MAX_LEVELS:
            why='depth_limit'
            break
    return dict(bids=retained,stop_reason=why,first_excluded_price=excluded)


def check_clip(row,terms,rule):
    bids=row['bids']
    require(type(bids) is list and 1<=len(bids)<=MAX_LEVELS,'retained_depth')
    require(bids[0]==[row['point']['bid'],row['point']['bid_size']],'top_bid')
    for pair in bids:
        require(type(pair) is list and len(pair)==2,'level')
        require((positive(pair[0])*10**rule['counter_decimals']).denominator==1 and
                (positive(pair[1])*10**rule['base_decimals']).denominator==1,'level_precision')
    expected=clip(bids,step=terms['step'],largest=terms['largest'])
    if row['stop_reason']=='impact_limit':
        require(expected['stop_reason']=='provided_end','stop_priority')
        px=positive(row['first_excluded_price'])
        require(100*px<99*positive(bids[0][0]) and
                (px*10**rule['counter_decimals']).denominator==1,'bad_exclusion')
        expected.update(stop_reason='impact_limit',first_excluded_price=row['first_excluded_price'])
    require(all(expected[k]==row[k] for k in expected),'wrong_truncation')


def inspect_book(row,market,rule,book_terms=None):
    required=set(V['DETAIL_FIELDS'])
    if book_terms is not None:
        required.update({'bids','stop_reason','first_excluded_price'})
    require(type(row) is dict and set(row)==required and row['market']==market,'book_identity')
    params=V['market_rule'](rule,market)
    seen=row['receipt']['seen_ns']
    src=row['source_us']
    require(int64(src) and int64(row['source_seconds']) and src//10**6==row['source_seconds'],'stamp')
    age=seen-src*1000
    require(type(row['age_ns']) is int and row['age_ns']==age and 0<=age<=15*N,'source_age')
    obs=row['point']
    require(type(obs) is dict and set(obs)=={'market','source_ms','seen_ms','ask','bid','ask_size','bid_size'}
            and obs['market']==market,'point_market')
    require(int64(obs['seen_ms']) and int64(obs['source_ms']) and obs['source_ms']==src//1000
            and obs['seen_ms']==seen//10**6,'point_clock')
    require(positive(obs['ask'])>positive(obs['bid']),'crossed')
    for k in ('ask','bid','ask_size','bid_size'):
        prec=rule['base_decimals' if k.endswith('_size') else 'counter_decimals']
        require((positive(obs[k])*10**prec).denominator==1,'point_precision')
    if book_terms is not None:
        check_clip(row,book_terms,rule)
    return {'market':market,'parameters':params,'rule':rule,'point':obs,'age_ns':age,
            'seen_ns':seen,'source_us':src,'bids':row.get('bids'),
            'stop_reason':row.get('stop_reason'),'issue':None}


def inspect(record,visit,targets=None):
    start,end=SLOTS[visit]
    require((visit=='First')==(targets is None),'wrong_targets')
    require(type(record) is dict and record['visit']==visit and record['venue']=='Bitstamp'
            and record['status']=='complete' and record['research_only'] is True
            and type(record['orders']) is int and record['orders']==0,'incomplete')
    begin,finish=record['started_ns'],record['finished_ns']
    require(int64(begin) and int64(finish) and start<=begin<finish<end,'outside_window')
    last=V['receipt'](record['rules_receipt'],'/api/v2/markets/',begin,finish)
    require(type(record['rules']) is dict and set(record['rules'])==set(MARKETS),'markets')
    rows=record['books']
    require(type(rows) is list and len(rows)==len(MARKETS)
            and [r['market'] for r in rows]==list(MARKETS),'book_order')
    out={}
    for market,row in zip(MARKETS,rows):
        path='/api/v2/order_book/'+market.replace('-','').lower()+'/'
        last=V['receipt'](row['receipt'],path,last,finish)
        try:
            term=targets[market] if targets is not None else None
            out[market]=inspect_book(row,market,record['rules'][market],term)
        except (ValueError,TypeError,KeyError,ArithmeticError):
            out[market]={'issue':'book_or_rule'}
    return out


def assessed(record,visit,targets=None):
    try:
        return inspect(record,visit,targets)
    except (TypeError,KeyError,ValueError,ArithmeticError,IndexError,AttributeError):
        return {m:{'issue':'missing_visit' if record is None else 'invalid_visit'} for m in MARKETS}


def pair(a,b):
    if a['issue'] or b['issue']:
        return a['issue'] or b['issue']
    if a['market']!=b['market'] or a['rule']!=b['rule']:
        return 'market_or_rules_changed'
    if not 900*N<=b['seen_ns']-a['seen_ns']<=1200*N:
        return 'receipt_gap'
    if not 900*N<=(b['source_us']-a['source_us'])*1000<=1200*N:
        return 'source_gap'
    return None


def entries(record):
    first=assessed(record,'First')
    plans=[]
    targets={}
    for capital in PROBES:
        for allocation in BUDGETS:
            for fee in FEES:
                cap=fixed_cents(capital*allocation//len(MARKETS))
                lots=[]
                for market in MARKETS:
                    one=first[market]
                    calc=ENTRY(one.get('point'),None,capital=capital,cap=cap,fee_bps=fee,
                               **one.get('parameters',{}))
                    qty=calc['quantity']
                    if one['issue']:
                        fallback={'min_notional':None,'base_step':None}
                    else:
                        fallback=one['parameters']
                        require(F(qty)<=positive(one['point']['ask_size']),'too_large')
                        require(F(qty)%F(fallback['base_step'])==0,'step')
                    reason=one['issue'] or ('entered' if calc['entry_cost'] else calc['reason'])
                    lots.append(dict(market=market,quantity=qty,entry_cost=calc['entry_cost'],
                                     entry_fee=calc['entry_fee'],entry_gross=calc['entry_gross'],
                                     step=fallback['base_step'],minimum=fallback['min_notional'],reason=reason))
                    if not one['issue'] and (market not in targets or F(qty)>F(targets[market]['largest'])):
                        targets[market]={'largest':qty,'step':fallback['base_step']}
                debit=sum(cents(r['entry_cost']) for r in lots if r['entry_cost'])
                require(debit<=capital*allocation,'allocation')
                plans.append(dict(capital_usd=capital,allocation_pct=allocation,fee_bps=fee,cap_usd=cap,
                                  entry_debit_usd=fixed_cents(debit),cash_after_entries_usd=fixed_cents(capital*100-debit),
                                  entries=lots))
    return dict(research_only=True,orders=0,targets=targets,plans=plans)
