"""Aggregate-only formatting and matched follow-up checks, with no file or browser I/O."""
from dataclasses import dataclass
from .report import Observation
from .schema import Market, finite


@dataclass(frozen=True, slots=True)
class Followup:
    market: Market
    cycle: int
    horizon: int
    at: float
    delay: float
    units: int
    minimum_ratio: float
    impact: float


def public_followups(original, units, readings):
    """Match exact fictional units and timing. Absence is distinct from a zero move."""
    if (type(original) is not Observation or original.quoted_at is None
            or type(units) is not int or units <= 0):
        raise ValueError("Opening evidence required")
    found = {300: None, 900: None}
    for item in readings:
        if (type(item) is not Followup or item.market != original.market
                or type(item.cycle) is not int or item.cycle != original.cycle
                or type(item.horizon) is not int or item.horizon not in found
                or found[item.horizon] is not None or not finite(item.at, 1)
                or not finite(item.delay, 0, 45) or type(item.units) is not int or item.units != units
                or not finite(item.minimum_ratio) or item.minimum_ratio <= 0 or not finite(item.impact, 0, 1)):
            raise ValueError("Unmatched or duplicate follow-up")
        delta = item.at - original.quoted_at - item.horizon
        if not 0 <= delta <= 45 or abs(delta - item.delay) > .02:
            raise ValueError("Invalid observation timing")
        found[item.horizon] = 100 * (item.minimum_ratio - 1)
    return found


def render(summary):
    """Display counts only. No input labels, identifiers, amounts or records are echoed."""
    cohort = summary["case_stats"]["all"]
    n = cohort["n"]
    if type(n) is not int or n < 0:
        raise ValueError("Invalid cohort size")
    lines = []
    for field, label in (("five", "Five minutes"), ("fifteen", "Fifteen minutes")):
        item = cohort[field]
        seen, missing, costed = item["seen"], item["missing"], item["priced_costs"]
        if (not all(type(v) is int and v >= 0 for v in (seen, missing, costed))
                or seen + missing != n or costed > seen):
            raise ValueError("Contradictory coverage")
        lines.append(f"{label} had {seen} of {n} marks, {missing} missing and {costed} cost estimates.")
    return "\n".join(lines)
