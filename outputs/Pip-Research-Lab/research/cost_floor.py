"""Exact decimal hurdles for hypothetical costs in arbitrary funding units."""
from dataclasses import dataclass
from decimal import Decimal as D, InvalidOperation, ROUND_CEILING, ROUND_DOWN, localcontext


def positive(value):
    if type(value) not in (D, str, float, int):
        raise ValueError("A numeric value is required")
    try:
        result = D(str(value))
    except InvalidOperation as exc:
        raise ValueError("Malformed decimal") from exc
    if not result.is_finite() or result <= 0:
        raise ValueError("A finite positive value is required")
    return result


@dataclass(frozen=True, slots=True)
class Schedule:
    """Integer cost units. The caller supplies every assumption."""
    standard_deposit: int
    extended_deposit: int
    max_fee: int
    reserve_floor: int
    decimals: int

    def __post_init__(self):
        amounts = self.standard_deposit, self.extended_deposit, self.max_fee, self.reserve_floor
        if (not all(type(n) is int and 0 <= n < 2**64 for n in amounts)
                or self.max_fee <= 0 or type(self.decimals) is not int or not 0 <= self.decimals <= 12):
            raise ValueError("Invalid integer-unit cost schedule")


@dataclass(frozen=True, slots=True)
class Costs:
    principal: D
    basis: D
    deposit: D
    exit_fee: D
    immediate_cushion_ceiling: D
    trigger_stop_pct: D
    trigger_first_pct: D
    trigger_second_pct: D
    exit_minimum_raw: int
    frictionless_move_pct: D
    quote_move_pct: D | None
    same_notional: bool


def model(plan, unit_value, *, schedule, cap, min_entry, fee,
          extended=True, new_asset=True, new_bridge=True, quoted_in=None, quoted_out=None):
    """Round principal down and minimum proceeds up. A resized quote is illustrative only."""
    if (type(schedule) is not Schedule or type(fee) is not int or not 0 < fee <= schedule.max_fee
            or not all(type(x) is bool for x in (extended, new_asset, new_bridge))):
        raise ValueError("Invalid scenario")
    if not ((quoted_in is None and quoted_out is None) or all(
            type(q) is int and 0 < q < 2**64 for q in (quoted_in, quoted_out))):
        raise ValueError("A matched pair of positive integer quantities is required")
    with localcontext(prec=64):
        p, unit, limit, lower = map(positive, (plan, unit_value, cap, min_entry))
        scale = D(10) ** schedule.decimals
        if not lower <= p <= limit or p * scale != int(p * scale):
            raise ValueError("Planned value exceeds bounds or precision")
        if quoted_in is not None and p * scale != quoted_in:
            raise ValueError("Quote size differs from planned value")
        asset = schedule.extended_deposit if extended else schedule.standard_deposit
        required = asset + schedule.standard_deposit
        f = schedule.max_fee * unit
        if lower + max(schedule.reserve_floor, required) * unit + f > limit:
            raise ValueError("Minimum and reserves exceed the cap")
        principal = min(p, limit - required * unit - f).quantize(1 / scale, rounding=ROUND_DOWN)
        if principal < lower:
            raise ValueError("Rounded principal falls below the minimum")
        deposit = (new_asset * asset + new_bridge * schedule.standard_deposit) * unit
        basis = principal + fee * unit + deposit
        cushion = D(".97") * principal - f - D(".85") * basis
        stop_min = int((D(".85") * basis + f) * scale) + 1
        fee_min = int(((D(".95") * principal + f + fee * unit) * scale)
                      .to_integral_value(rounding=ROUND_CEILING))

        def move(x):
            return 100 * (x / principal - 1)

        quote = None if quoted_in is None else move((basis + f) * quoted_in / quoted_out)
        return Costs(principal, basis, deposit, f, cushion, move(D(".85") * basis),
                     move(D("1.20") * basis), move(D("1.40") * basis), max(stop_min, fee_min),
                     move(basis + f), quote, quoted_in is not None and principal == p)


def fresh_mint_capacity(*, available, schedule, fee, keep, first_bridge=True, exits=1, extended=True):
    """Bound sequential cycles with no refunds, top-ups, or replenishment."""
    if (type(schedule) is not Schedule or type(available) is not int or available < 0
            or type(keep) is not int or keep < 0 or type(first_bridge) is not bool
            or type(extended) is not bool or type(exits) is not int or not 1 <= exits <= 3
            or type(fee) is not int or not 0 < fee <= schedule.max_fee):
        raise ValueError("Invalid capacity inputs")
    deposit = schedule.extended_deposit if extended else schedule.standard_deposit
    once = schedule.standard_deposit if first_bridge else 0
    per_cycle = deposit + (1 + exits) * fee
    count = max(0, (available - keep - once) // per_cycle)
    return count, available - count * per_cycle - (once if count else 0)
