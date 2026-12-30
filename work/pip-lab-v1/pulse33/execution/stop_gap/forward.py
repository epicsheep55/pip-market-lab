"""Pure paper arithmetic, no input collection or market calls."""
from decimal import Decimal, Context, ROUND_CEILING, ROUND_FLOOR, localcontext
import re

CENT = Decimal("0.01")
STEPS = {"BTC-USD": Decimal("0.00000001"), "ETH-USD": Decimal("0.00000001"),
         "SOL-USD": Decimal("0.001")}
OBS = {"market", "seen_ms", "source_ms", "bid", "ask", "bid_size", "ask_size"}


def _number(value, *, zero=False):
    """Read a finite non-negative base-ten quantity without float conversion."""
    if type(value) is int:
        value = str(value)
    if type(value) is not str or not re.fullmatch(r"[0-9]{1,30}(?:\.[0-9]{1,30})?", value):
        raise ValueError("invalid_decimal")
    result = Decimal(value)
    if not zero and result <= 0:
        raise ValueError("nonpositive")
    return result


def _text(value):
    s = format(value, "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


def _cost(notional, bps):
    return notional * bps / 10000


def _entry_qty(ask, available, allocation, step, bps):
    """Round quantity down in whole lots using the earlier snapshot only."""
    with localcontext(Context(prec=384)):
        unit = ask * step
        spend = unit + _cost(unit, bps)
        return min(available // step, allocation // spend) * step


def _money(value):
    if type(value) is Decimal:
        if not value.is_finite() or not -30 <= value.as_tuple().exponent <= 30:
            raise ValueError("invalid_money")
        value = format(value, "f")
    v = _number(value)
    if v != v.quantize(CENT):
        raise ValueError("fractional_cent")
    return v.quantize(CENT)


def _point(row):
    if row is None:
        raise ValueError("missing")
    if type(row) is not dict or set(row) != OBS:
        raise ValueError("schema")
    if type(row["market"]) is not str or row["market"] not in STEPS:
        raise ValueError("market")
    if any(type(row[k]) is not int or not 0 <= row[k] < 253402300800000
           for k in ("seen_ms", "source_ms")):
        raise ValueError("clock")
    age = row["seen_ms"] - row["source_ms"]
    if age < 0:
        raise ValueError("future")
    if age > 15000:
        raise ValueError("stale")
    fields = ("bid", "ask", "bid_size", "ask_size")
    if any(type(row[k]) is not str for k in fields):
        raise ValueError("decimal_type")
    parsed = {k: _number(row[k]) for k in fields}
    if parsed["bid"] >= parsed["ask"]:
        raise ValueError("crossed_or_locked")
    return parsed


def evaluate(earlier, later, *, capital, cap, fee_bps=60,
             min_gap_ms=30000, max_gap_ms=3600000, min_notional="1", base_step=None):
    """Return one hypothetical market result. Aggregate cash from capital only once."""
    with localcontext(Context(prec=384)):
        capital, cap = _money(capital), _money(cap)
        if capital not in (8, 40000) or cap > (capital / 3).quantize(CENT, rounding=ROUND_FLOOR):
            raise ValueError("allocation")
        if type(fee_bps) is not int or not 0 <= fee_bps < 10000:
            raise ValueError("fee_bps")
        if (type(min_gap_ms) is not int or type(max_gap_ms) is not int
                or not 0 < min_gap_ms <= max_gap_ms):
            raise ValueError("gap_configuration")
        market = earlier.get("market") if type(earlier) is dict else None
        if type(market) is not str or market not in STEPS:
            market = None
        if type(min_notional) is not str or _number(min_notional) < 1:
            raise ValueError("min_notional")
        threshold = _number(min_notional)
        step = STEPS.get(market)
        if base_step is not None:
            if type(base_step) is not str:
                raise ValueError("base_step")
            configured = _number(base_step)
            if step is not None and configured < step:
                raise ValueError("base_step")
            step = configured
        result = dict(research_only=True, orders=0, market=market,
                      capital=str(capital), cap=str(cap), fee_bps=fee_bps,
                      min_notional=_text(threshold), base_step=_text(step) if step else None,
                      status="no_entry", reason=None, quantity="0", residual="0",
                      entry_cost=None, exit_proceeds=None, cash=str(capital), pnl=None,
                      entry_gross=None, entry_fee=None, exit_gross=None, exit_fee=None,
                      seen_gap_ms=None, source_gap_ms=None)
        try:
            first = _point(earlier)
        except ValueError as exc:
            return dict(result, reason="earlier_" + str(exc))

        qty = _entry_qty(first["ask"], first["ask_size"], cap, step, fee_bps)
        gross = qty * first["ask"]
        if qty == 0:
            return dict(result, reason="entry_increment")
        if gross < threshold:
            return dict(result, reason="entry_minimum")
        fee = _cost(gross, fee_bps)
        debit = (gross + fee).quantize(CENT, rounding=ROUND_CEILING)
        assert debit <= cap and qty <= first["ask_size"]
        result.update(status="open", quantity=_text(qty), residual=_text(qty),
                      entry_cost=str(debit), cash=str(capital - debit),
                      entry_gross=_text(gross), entry_fee=_text(fee))
        try:
            second = _point(later)
        except ValueError as exc:
            return dict(result, reason="later_" + str(exc))
        if later["market"] != market:
            return dict(result, reason="market_mismatch")
        result.update(seen_gap_ms=later["seen_ms"] - earlier["seen_ms"],
                      source_gap_ms=later["source_ms"] - earlier["source_ms"])
        for k in ("seen_gap_ms", "source_gap_ms"):
            if not min_gap_ms <= result[k] <= max_gap_ms:
                return dict(result, reason=k.removesuffix("_ms"))
        if second["bid_size"] < qty:
            return dict(result, reason="exit_depth")
        proceeds = qty * second["bid"]
        if proceeds < threshold:
            return dict(result, reason="exit_minimum")
        fee = _cost(proceeds, fee_bps)
        credit = (proceeds - fee).quantize(CENT, rounding=ROUND_FLOOR)
        result.update(status="closed", reason="complete", residual="0",
                      exit_gross=_text(proceeds), exit_fee=_text(fee),
                      exit_proceeds=str(credit), pnl=str(credit - debit),
                      cash=str(capital - debit + credit))
        return result
