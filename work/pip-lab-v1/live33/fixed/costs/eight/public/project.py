"""Native $8 arithmetic. No requests, portfolio, selection or approval calls."""
from fractions import Fraction as F
from hashlib import sha256
from math import ceil, floor
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent


def _pinned(path, pin):
    if sha256(path.read_bytes()).hexdigest() != pin:
        raise ValueError('Monetary dependency changed')
    return run_path(str(path))


OLD = _pinned(HERE.parent/'model.py','a997939e784a3dc2563e421c0ddee78064785ed2bfbf45e8bfaf669ca2d77f33')
TERMS = _pinned(HERE/'reversal/terms.py','c53eb18d803a1e0af860e807775f74e6710bdc4022fb31372717231d1ea11b67')
_rates, _uint, _target = OLD['_rates'], OLD['_uint'], OLD['_target']
FEE, MAX_RENT = OLD['FEE'], OLD['RESERVE']
CAP, FLOOR = OLD['HIGH'], OLD['LOW']
CORE = {'bound','amount','buy_min','sell_in','sell_min','usdc_usd','sol_usd',
        'btc_change_pct','sol_change_pct','volatility_pct','liquidity_usd'}
OPTIONAL = {'reserve','rent','spot_usd','token_decimals'}


def later(p, entry_sol, entry_usdc, rent, sale_sol, sale_usdc, exit_rent):
    """Same whole lot, no intervening flows or refunds. Returns a target, never a sale."""
    _target(p)
    if None in (entry_sol,entry_usdc,rent,sale_sol,sale_usdc,exit_rent):
        return None
    entry, debit = _rates(entry_sol, entry_usdc)
    exit_unit, credit = _rates(sale_sol, sale_usdc)
    gross_cost = p*max(1,debit) + (FEE + _uint(rent,0,MAX_RENT))*entry
    gross_cost += (FEE + _uint(exit_rent,0,MAX_RENT))*exit_unit
    return ceil(gross_cost/min(F(1),credit))


def cash(p, sol, usdc, rent, back):
    """Exact lamport ceiling, separate from fixed gas or rounded planner estimates."""
    _target(p)
    _uint(back,1)
    unit,r = _rates(sol,usdc)
    fee,paid,v = FEE*unit,p*max(1,r),min(F(1),r)
    need = ceil((F(19,20)*paid + 2*fee)/v)
    room = floor((CAP-paid-fee)/unit)
    restore = later(p,sol,usdc,rent,sol,usdc,0)
    return dict(need95=need, risk_ok=back>=need, room_lamports=room,
                need_if_released=ceil((paid+2*fee)/v), need_cash=restore,
                cap_ok=None if rent is None else rent<=room,
                restores=None if rent is None else back>=restore,
                fee_each_micro_usd=str(fee), net_before_setup_micro_usd=str(back*v-2*fee),
                entry_micro_usd=None if rent is None else str(paid+(FEE+rent)*unit),
                locked_micro_usd=None if rent is None else str(rent*unit),
                min_native_lamports=None if rent is None else 1000000+4*FEE+rent,
                floor_ok=p*v>=FLOOR)


def _gas(p, r, g, back):
    paid,v=p*max(1,r),min(F(1),r)
    need=ceil((F(19,20)*paid+2*g)/v)
    return dict(each_micro_usd=g, need95=need, risk_ok=back>=need,
                net_before_setup_micro_usd=str(back*v-2*g),
                need_without_deposit=ceil((paid+2*g)/v))


def _result(reason):
    return dict(status='hold',reasons=[reason] if reason else [],
                profile=dict(equity_micro_usd=8000000,cash_micro_usd=7400000,
                             min_micro_usd=FLOOR,cap_micro_usd=CAP),
                reference=None,ceiling=None,rounded_plan=None,sizing=None,later=None,
                actual_fee=None,actual_rent=None,actual_profit=None,eligibility=None,
                verified_trades=0,live_authority=False)


def _assess(row):
    if type(row) is not dict or not row.keys() <= CORE | OPTIONAL:
        return _result('unsupported_record')
    if any(row.get(key) is None for key in CORE) or row.get('bound') is not True:
        return _result('missing_or_unbound')
    p=row['amount']
    _target(p)
    sol,usdc=row['sol_usd'],row['usdc_usd']
    unit,r=_rates(sol,usdc)
    if p == 800000:
        return _result('no_public_top_tier_and_fee_exceeds_cap')
    if _uint(row['buy_min'],1) != _uint(row['sell_in'],1):
        return _result('wrong_reverse_lot')
    back=_uint(row['sell_min'],1)
    terms=TERMS['terms'](p,row['btc_change_pct'],row['sol_change_pct'],
                         row['volatility_pct'],row['liquidity_usd'],sol)
    if terms['status']!='conditional':
        return _result('profile_or_macro')
    if F(row['liquidity_usd']) < 25000:
        return _result('depth')
    if any(F(str(float(x)))!=F(x) for x in (usdc,sol)):
        return _result('ambiguous_rate_precision')
    reserve,rent=row.get('reserve'),row.get('rent')
    if rent is not None:
        _uint(rent,0,MAX_RENT)
    lot=OLD['size'](p,sol,usdc,reserve)
    out=_result(None)
    out.update(sizing=lot)
    if not lot['full_gate']:
        out['reasons'].append('full_provision_fails')
    elif lot['raw'] is None:
        out['reasons'].append('missing_reserve')
    elif not lot['same']:
        out['reasons'].append('fresh_pair_required')
    if reserve is not None and rent is not None and rent>reserve:
        return _result('setup_exceeds_provision')
    if rent is None:
        out['reasons'].append('missing_deposit')

    # A bound preview can be priced at its own original amount even if no
    # funded lot matches. Never apply its minimum to a resized quantity.
    ceiling=cash(p,sol,usdc,rent,back)
    ceiling.update(opening_ok=None, opening_room_lamports=None)
    if row.get('spot_usd') is None or row.get('token_decimals') is None:
        out['reasons'].append('missing_opening_mark')
    else:
        spot=TERMS['_decimal'](row['spot_usd'],0,10**20)
        decimals=_uint(row['token_decimals'],0,18)
        if spot<=0 or F(str(float(spot)))!=F(spot):
            return _result('invalid_spot')
        mark=F(spot)*row['buy_min']*1000000/(10**decimals)
        if not (97*p*r<=100*mark<=103*p*r and 97*mark<=100*back*r<=103*mark):
            return _result('outside_market_band')
        net=min(mark,F(97,100)*p*min(1,r),back*min(1,r))-FEE*unit
        max_rent=ceil((net*F(20,17)-p*max(1,r)-FEE*unit)/unit)-1
        ceiling.update(opening_room_lamports=max_rent,opening_ok=None if rent is None else rent<=max_rent)
    out.update(reference=dict(_gas(p,r,terms['gas_micro'],back),calm=terms['calm']),
               rounded_plan=_gas(p,r,terms['ceiling_micro'],back),ceiling=ceiling)
    if not ceiling['floor_ok'] or ceiling['cap_ok'] is False:
        out['reasons'].append('debit_limit')
    if ceiling['opening_ok'] is False:
        out['reasons'].append('opening_stop')
    if not ceiling['risk_ok']:
        out['reasons'].append('ceiling_95')
    if not out['reasons']:
        out.update(status='conditional',later=dict(lot=row['buy_min'],
                   need_if_rates_unchanged_no_new_setup=ceiling['need_cash'],
                   observed_sale=None))
    return out


def project(row):
    """Compact numerical diagnostics only. No row can be a permission or a paper fill.

    bound must come from an external check of the clock, identities, exact
    amount, current valuation rates, safety, both prices and route receipts.
    """
    try:
        return _assess(row)
    except (TypeError,ValueError,ArithmeticError):
        return _result('malformed_amount_or_rate')
