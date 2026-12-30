"""PIP-608. Pure whole-share illustration. Inputs must pass upstream quote checks."""
from fractions import Fraction
import re
from typing import NamedTuple


CAPITAL, LIMIT = 40_000, 4_000
FEES = (0, 5, 20)
ZERO = Fraction(0)


def _price(value):
    if type(value) is not str or re.fullmatch(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", value) is None:
        raise ValueError("expected a plain decimal price string")
    price = Fraction(value)
    if price <= 0:
        raise ValueError("nonpositive price")
    return price


def _units(value):
    if type(value) is not int or value <= 0:
        raise ValueError("expected a positive integer displayed size")
    return value


def _decimal(value):
    """Only terminating decimal fractions reach this function."""
    if value is None:
        return None
    num, den = value.as_integer_ratio()
    twos = fives = 0
    while den % 2 == 0:
        twos += 1
        den //= 2
    while den % 5 == 0:
        fives += 1
        den //= 5
    if den != 1:
        raise ArithmeticError("nonterminating amount")
    places = max(twos, fives)
    if not places:
        return str(num)
    scaled = abs(num) * 2**(places - twos) * 5**(places - fives)
    text = str(scaled).zfill(places + 1)
    return ("-" if num < 0 else "") + text[:-places] + "." + text[-places:]


def _fee(gross, bps):
    return 1 + gross * bps / 10_000 if bps and gross else ZERO


def _size(price, units):
    return min(_units(units), (LIMIT - 1) // (price * Fraction(10020, 10000)))


def score(ask, ask_size, bid, bid_size):
    """Price arithmetic only. Use lock and finish for ticker matching across readings."""
    opening = _price(ask)
    size = _size(opening, ask_size)
    later = None if bid is None else _price(bid)
    supplied = None if bid_size is None else _units(bid_size)
    if size == 0:
        status, reason = "no_entry", "stress_debit_exceeds_cap"
    elif later is None or supplied is None:
        status, reason = "unpriced", "missing_exit"
    elif supplied < size:
        status, reason = "unpriced", "insufficient_bid_units"
    else:
        status, reason = "closed", None
    cases = {}
    cost = size * opening
    for bps in FEES:
        entry_fee = _fee(cost, bps)
        debit = cost + entry_fee
        idle = CAPITAL - debit
        sale = exit_fee = fees = gross = net = pct = ending = None
        if status == "closed":
            sale = size * later
            exit_fee = _fee(sale, bps)
            fees = entry_fee + exit_fee
            gross = sale - cost
            net = gross - fees
            ending = idle + sale - exit_fee
            pct = net * 100 / debit
            if ending != CAPITAL + net:
                raise ArithmeticError("account reconciliation")
        elif status == "no_entry":
            exit_fee, fees, ending = ZERO, ZERO, CAPITAL
        if not 0 <= debit <= LIMIT or idle < 0:
            raise ArithmeticError("opening debit")
        values = dict(entry_value=cost, entry_fee=entry_fee, opening_debit=debit,
                      idle_cash=idle, sale_value=sale, exit_fee=exit_fee,
                      gross=gross, fees=fees, net=net, ending_cash=ending,
                      cash_change=None if ending is None else ending - CAPITAL,
                      return_pct=None if pct is None else round(pct, 12))
        cases[str(bps)] = dict(size=size, **{k: _decimal(v) for k, v in values.items()},
                              return_pct_ratio=None if pct is None else list(pct.as_integer_ratio()))
    return dict(status=status, reason=reason, size=size, cases=cases)


class Locked(NamedTuple):
    ticker: str
    ask: str
    ask_size: int
    size: int


def lock(ticker, ask, ask_size):
    """Capture the entry before receiving an exit. The caller seals this record."""
    if type(ticker) is not str or not ticker or not ticker.isprintable() or ticker.strip() != ticker:
        raise ValueError("invalid ticker")
    return Locked(ticker, ask, ask_size, _size(_price(ask), ask_size))


def finish(locked, ticker, bid, bid_size):
    if not isinstance(locked, Locked) or type(locked.size) is not int or locked != lock(*locked[:3]):
        raise ValueError("changed opening quantity")
    if not (ticker is None and bid is None and bid_size is None):
        if type(ticker) is not str or ticker != locked.ticker:
            raise ValueError("different ticker")
    return score(locked.ask, locked.ask_size, bid, bid_size)
