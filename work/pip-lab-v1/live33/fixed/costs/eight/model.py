"""Pure synthetic arithmetic, without quotes, permissions, accounts or decisions.

Principal and reverse minimum are micro-USDC. Both network fees, the sizing
reserve and deposit are lamports. Rates are exact plain decimal strings.
No sale setup, extra costs or price change are in this narrow comparison.
"""
from fractions import Fraction as F
from hashlib import sha256
from math import ceil, floor
from pathlib import Path
from runpy import run_path

_path = Path(__file__).resolve().parent.parent / 'next' / 'row.py'
if sha256(_path.read_bytes()).hexdigest() != 'd0b376c4df3c8c66daace372b51030ecaea61420f1ea68f979d0107143b481d4':
    raise ValueError('Earlier synthetic arithmetic changed')
_prior = run_path(str(_path))
_uint, _rates = _prior['_uint'], _prior['_rates']
_minimum = _prior['MODEL']['minimum']
FEE, RESERVE = _prior['FEE'], _prior['MAX_RENT']
LOW, HIGH = 400000, 800000


def _target(p):
    if type(p) is not int or p not in (LOW, 600000, HIGH):
        raise ValueError('Expected one of the three nominal USDC amounts')


def size(p, sol, rate, reserve):
    """Conditional size under the $8 profile, prior to all remaining vetoes."""
    _target(p)
    unit, r = _rates(sol, rate)
    if reserve is not None:
        _uint(reserve, 1, RESERVE)
    debit_rate = max(F(1), r)
    minimum = ceil(LOW / min(F(1), r))
    if minimum * debit_rate + (FEE + RESERVE) * unit > HIGH:
        return dict(full_gate=False, preliminary=None, refine=False, raw=None, same=False)

    def amount(held):
        ceiling = floor((HIGH - (FEE + held) * unit) / debit_rate)
        return min(ceiling, max(minimum, floor(p / r)))

    first = amount(RESERVE)
    refine = p >= (first + 1) * r
    raw = first if not refine else (None if reserve is None else amount(reserve))
    return dict(full_gate=True, preliminary=first, refine=refine, raw=raw, same=raw == p)


def money(p, sol, rate, buy, sell, rent, back):
    """Nominal comparison, even when the lot is unavailable. Use compare for a preview.

    Returned case is hypothetical immediate recovery of the full deposit at
    zero extra cost. Only locked cash counts for the primary comparison.
    """
    _target(p)
    for value, lower, upper in ((buy, 1, FEE), (sell, 1, FEE),
                                (rent, 0, RESERVE), (back, 1, 2**64 - 1)):
        if value is not None:
            _uint(value, lower, upper)
    if sol is not None:
        _rates(sol, '1')
    if rate is not None:
        _rates('1', rate)
    if any(x is None for x in (sol, rate, buy, sell, rent, back)):
        return dict(status='unknown', need_locked=None, need_returned=None,
                    restores=None, cap_80=None, cap_62=None, floor_ok=None)
    unit, r = _rates(sol, rate)
    credit = min(F(1), r)
    principal = p * max(F(1), r)
    fees, locked = (buy + sell) * unit, rent * unit
    entry = principal + (buy + rent) * unit
    needed = ceil((principal + fees + locked) / credit)
    released = ceil((principal + fees) / credit)
    return dict(status='conditional', need_locked=needed, need_returned=released,
                restores=back >= needed, restores_if_released=back >= released,
                entry_micro_usd=str(entry), fees_micro_usd=str(fees),
                held_micro_usd=str(locked), cap_80=entry <= HIGH,
                cap_62=entry <= _prior['C'], floor_ok=p * credit >= LOW,
                delta_locked_micro_usd=str(back * credit - principal - fees - locked),
                delta_released_micro_usd=str(back * credit - principal - fees))


def compare(p, sol, rate, buy, sell, rent, reserve, pair):
    """One exact nominal preview. Already net swap minima, no scaling or resale.

    The caller supplies independently bound upstream quantities, including
    the guaranteed buy tokens and the reverse input in identical raw units.
    Identity, quote validity, funding and independent vetoes stay external.
    """
    if reserve is not None:
        _uint(reserve, 1, RESERVE)
    if pair is not None:
        if type(pair) is not dict or not pair.keys() <= {'entry','buy_min','sell_in','sell_min'}:
            raise ValueError('Expected four bound quantities')
        for x in pair.values():
            if x is not None:
                _uint(x, 1)
    back = None if pair is None else pair.get('sell_min')
    cash = money(p, sol, rate, buy, sell, rent, back)

    def hold(reason):
        return dict(status=reason, restores=None, need_locked=None, need_returned=None)

    if pair is None or len(pair) != 4 or any(x is None for x in pair.values()):
        return hold('missing_pair')
    if pair['entry'] != p or pair['buy_min'] != pair['sell_in']:
        return hold('lot_mismatch')
    if cash['status'] == 'unknown':
        return hold('unknown_cost_or_rate')
    lot = size(p, sol, rate, reserve)
    if not lot['full_gate']:
        return hold('full_reserve_block')
    if lot['raw'] is None:
        return hold('unknown_reservation')
    if not lot['same']:
        return hold('resize_requote')
    if lot['refine'] and rent > reserve:
        return hold('reserve_exceeded')
    if not (cash['floor_ok'] and cash['cap_80']):
        return hold('entry_block')
    return cash


def band(p, rent):
    """Optimistic upper bound at par for one unchanged mark and two ceiling fees."""
    _target(p)
    _uint(rent, 0, RESERVE)
    upper = _minimum(p * 103 * 103 // 10000, 75)
    return dict(upper=upper, max_sol=str(F((upper - p) * 1000, 2 * FEE + rent)))


def flat(p):
    """Invented par Build amounts, six token decimals and a common $1 spot."""
    _target(p)
    tokens = _minimum(p, 75)
    return dict(entry=p, buy_min=tokens, sell_in=tokens, sell_min=_minimum(tokens, 75))
