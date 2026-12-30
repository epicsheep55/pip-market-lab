"""Spending limits for the default account and an explicit local wallet choice.

The first funded principal is immutable. No input from the public scanner,
dashboard, MCP or environment changes the private book's choice or its cap.
"""
import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_DOWN, localcontext

FIXED = "fixed"
BALANCE = "balance_no_pause"
BUDGET = Decimal("10.00")
FLOOR = Decimal("8.50")
MIN_ENTRY = Decimal("0.50")
MAX_ENTRY = Decimal("1.00")

if not (0 < MIN_ENTRY == BUDGET * Decimal(".05")
        and MAX_ENTRY == BUDGET * Decimal(".10")
        and FLOOR == BUDGET * Decimal(".85")):
    raise ValueError("Invalid fixed spending limits")


@dataclass(frozen=True, slots=True)
class Limits:
    mode: str = FIXED
    floor: Decimal = FLOOR
    min_entry: Decimal = MIN_ENTRY
    max_entry: Decimal = MAX_ENTRY


_FIXED = Limits()
_CAPITAL = re.compile(r"(?:[0-9]|10)(?:\.[0-9]{1,80})?")


def balance_limits(capital: str | Decimal) -> Limits:
    """Use only the original net capital. Round both bounds toward the allowed interval."""
    if type(capital) is str:
        if not _CAPITAL.fullmatch(capital):
            raise ValueError("Invalid first funding amount")
        capital = Decimal(capital)
    if (type(capital) is not Decimal or not capital.is_finite() or not 0 < capital <= BUDGET
            or capital.as_tuple().exponent < -80):
        raise ValueError("First funding must be positive and at most $10")
    with localcontext(prec=96):
        lower = (capital * Decimal(".05")).quantize(Decimal(".01"), rounding=ROUND_CEILING)
        upper = (capital * Decimal(".10")).quantize(Decimal(".01"), rounding=ROUND_DOWN)
    if not Decimal(0) < lower <= upper <= MAX_ENTRY:
        raise ValueError("No valid order size for this initial balance")
    return Limits(BALANCE, Decimal(0), lower, upper)


def limits_for(view: Mapping) -> Limits:
    """Validate published account metadata, independently of entry authorization."""
    if not isinstance(view, Mapping):
        raise ValueError("Missing account view")
    mode = view.get("risk_mode", FIXED)
    if mode == FIXED:
        if view.get("halt_policy") == "no_pause":
            raise ValueError("Conflicting account controls")
        return _FIXED
    if (mode != BALANCE or view.get("funded") is not True
            or type(view.get("budget")) not in (float, int) or view["budget"] != float(BUDGET)
            or type(view.get("capital")) not in (float, int)
            or type(view.get("capital_exact")) is not str
            or type(view.get("halt_until", 0)) not in (float, int) or view.get("halt_until", 0) != 0
            or view.get("halt_policy", "no_pause") != "no_pause"
            or view.get("protective_stops_active", False) is not False):
        raise ValueError("Missing or conflicting balance profile")
    resolved = balance_limits(view["capital_exact"])
    if float(view["capital_exact"]) != view["capital"]:
        raise ValueError("First funding amount does not match")
    return resolved
