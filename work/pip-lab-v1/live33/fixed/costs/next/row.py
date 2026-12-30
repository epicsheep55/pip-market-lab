"""One synthetic cash exercise only. No input reader, client or trade permissions."""
from fractions import Fraction as F
from hashlib import sha256
from math import ceil, floor
from pathlib import Path
from re import fullmatch
from runpy import run_path

_model=Path(__file__).resolve().parent.parent/'model.py'
if sha256(_model.read_bytes()).hexdigest()!='ddbb9f6f589d600b121820b7816daafa10645767e7b6e9510cb8cf4907104389':
    raise ValueError('Prior synthetic monetary model changed')
MODEL=run_path(str(_model))
P,C,FEE,MAX_RENT,CAPITAL=500000,620000,50000,5000000,8000000
U64=2**64-1


def _uint(x,lo=0,hi=U64):
    if type(x) is not int or not lo<=x<=hi:
        raise ValueError('Expected integer raw units in range')
    return x


def _rate(s,lo,hi):
    if type(s) is not str or not fullmatch(r'(0|[1-9][0-9]{0,5})(\.[0-9]{1,14})?',s):
        raise ValueError('Expected exact decimal')
    v=F(s)
    if not lo<=v<=hi:
        raise ValueError('Unsupported rate')
    return v


def _rates(sol,rate):
    return _rate(sol,F(1,100),100000)/1000,_rate(rate,F(995,1000),F(1005,1000))


def _exact(x):
    """Store exact fractional microdollars with no binary rounding."""
    return str(F(x))


def thresholds(sol,rate,rent,back,worst):
    """Necessary best-case minimums, independent of the screening estimate.

    Worst is the total USD value in millionths of all guaranteed tokens.
    The opening stop is strict. The 95% and full cash inequalities allow ties.
    """
    u,r=_rates(sol,rate)
    _uint(rent,0,MAX_RENT)
    _uint(back,1)
    if type(worst) not in (int,F) or worst<=0:
        raise ValueError('Missing value of guaranteed tokens')
    v=min(F(1),r)
    paid=P*max(F(1),r)
    fee=FEE*u
    debit=paid+fee+rent*u
    stop=F(17,20)*debit
    best=min(worst,F(97,100)*P*v)
    need=ceil((F(19,20)*paid+2*fee)/v)
    both=max(need,floor((stop+fee)/v)+1) if best-fee>stop else None
    return dict(need95=need,need_both=both,cap_ok=debit<=C,
                opening=min(best,back*v)-fee>stop,recovery=back>=need,
                restore=ceil((debit+fee)/v),actual_fee=None,
                entry_micro_usd=_exact(debit),fee_per_leg_micro_usd=_exact(fee),
                deposit_micro_usd=_exact(rent*u),net_before_rent_micro_usd=_exact(back*v-2*fee))


def flow(usdc,native,target,bridge,later):
    """USDC and SOL are distinct. The immediate reverse is never booked."""
    _uint(usdc,P)
    rent=_uint(target,0,MAX_RENT)+_uint(bridge,0,MAX_RENT)
    _uint(rent,0,MAX_RENT)
    _uint(native,1200000+rent)
    closed=later is not None
    sale=_uint(later,1) if closed else 0
    paid=FEE*(1+int(closed))
    return dict(state='closed' if closed else 'open',remaining_usdc=_uint(usdc-P+sale),
                remaining_native=native-rent-paid,locked=rent,paid_network=paid)


def revalue(usdc,native,locked,back,sol,rate):
    """Mark free balances at the sale's independent conversion rates."""
    ledger=flow(usdc,native,locked,0,_uint(back,1))
    u,r=_rates(sol,rate)
    free=ledger['remaining_usdc']*r+ledger['remaining_native']*u
    hold=usdc*r+native*u
    before=(usdc-P)*r+ledger['remaining_native']*u
    return dict(free_end=_exact(free),versus_eight=_exact(free-CAPITAL),
                versus_hold=_exact(free-hold),hold=_exact(hold),
                need_eight=max(0,ceil((CAPITAL-before)/r)),
                need_hold=max(0,ceil((hold-before)/r)))


def fixture():
    """Fictional two-hour observation interval and hypothetical boundary sale."""
    return dict(synthetic=True,assume_checked=True,usdc=7400000,native=10000000,
                sol='60',rate='1',review_rate='1',target=754475,bridge=0,extra=0,gas=20000,
                pair=MODEL['examples']()['favorable_build'],spot='1',
                entry_at=100,reverse_at=104,review_at=110,due_at=7300,
                sale=dict(at=7300,units=511138,quoted=555434,minimum=551269,
                          spot='1.087',sol='60',rate='1',extra=0))


def _spot(s):
    return _rate(s,F(1,10**14),999999)


def _shape(row,keys):
    if type(row) is not dict or row.keys()!=keys:
        raise ValueError('Incomplete or unsupported synthetic economics input')


def evaluate(row):
    """Pure arithmetic on one invented row. Prerequisites are assumptions only.

    Price points are USD millionths per raw token unit. Times are integer
    seconds on a fictitious clock. Entry and sale minimums already reflect
    swap costs. Extra costs must be explicitly zero on this narrow path.
    """
    schema=fixture()
    _shape(row,schema.keys())
    if row['synthetic'] is not True or row['assume_checked'] is not True:
        raise ValueError('Only checked synthetic assumptions are in scope')
    _uint(row['extra'],0,0)
    usdc,native,sol,rate=(row[k] for k in ('usdc','native','sol','rate'))
    u,r=_rates(sol,rate)
    _uint(usdc,P)
    _uint(native,10000000)
    if usdc*r+native*u!=CAPITAL:
        raise ValueError('Initial marked USDC plus free SOL must equal exactly eight dollars')
    target,bridge=row['target'],row['bridge']
    opening=flow(usdc,native,target,bridge,None)
    entry,reverse,review,due=(_uint(row[k],1) for k in ('entry_at','reverse_at','review_at','due_at'))
    if not (entry<=reverse<=review<=entry+60 and reverse<=entry+12 and due>review):
        raise ValueError('Missing, stale or out-of-order synthetic instants')
    pair=row['pair']
    _shape(pair,schema['pair'].keys())
    if pair['size']!=P:
        raise ValueError('Expected a nominal half-USDC purchase')
    spot=_spot(row['spot'])
    screen=MODEL['paired'](pair,row['gas'],rate,row['review_rate'],spot)
    costs=thresholds(sol,rate,target+bridge,pair['sell_min'],spot*pair['buy_min'])
    eligible=screen['meets'] and costs['cap_ok'] and costs['opening'] and costs['recovery']
    sale=row['sale']
    result=dict(synthetic=True,live_authority=False,verified_trades=0,
                state='held',reference=screen,ceiling=costs,ledger=None,
                initial_capital_micro_usd=CAPITAL,after_entry=None,comparison=None)
    if not eligible:
        if sale is not None:
            raise ValueError('A blocked comparison cannot fund a hypothetical sale')
        return result
    result.update(state='open',ledger=opening,after_entry=opening)
    if sale is None:
        return result
    _shape(sale,schema['sale'].keys())
    _uint(sale['extra'],0,0)
    if _uint(sale['at'],1)!=due or _uint(sale['units'],1)!=pair['buy_min']:
        raise ValueError('Wrong time or lot on the separate sale')
    back=_uint(sale['minimum'],1)
    out=_uint(sale['quoted'],1)
    later_spot=_spot(sale['spot'])
    _,later_rate=_rates(sale['sol'],sale['rate'])
    mark=sale['units']*later_spot
    if not (back==MODEL['minimum'](out,75) and 97*mark<=100*back*later_rate
            and 100*out*later_rate<=103*mark):
        raise ValueError('Sale price or minimum inconsistent')
    return dict(result,state='closed',ledger=flow(usdc,native,target,bridge,back),
                comparison=revalue(usdc,native,target+bridge,back,sale['sol'],sale['rate']))
