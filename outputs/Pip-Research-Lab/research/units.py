"""Independent checks on normalized, dimensionless research examples."""
from decimal import Decimal, localcontext
from .cost_floor import positive


def entry_test(bars):
    """Recalculate the closing breakout by cross multiplication."""
    if len(bars) != 4:
        return None
    prior = bars[:3]
    latest = bars[3]
    return (all(latest["c"] > b["h"] for b in prior)
            and 2 * Decimal(str(latest["v"])) >= sum(Decimal(str(b["v"])) for b in prior))


def budget_example(*, loss_fraction, stop_fraction, cap_fraction):
    """Bound a hypothetical fraction. No funds or order quantities are accepted."""
    loss, stop, cap = map(positive, (loss_fraction, stop_fraction, cap_fraction))
    if max(loss, stop, cap) > 1:
        raise ValueError("Use fractions of one")
    with localcontext(prec=64):
        share = min(cap, loss / stop)
        return {"share": share, "loss_fraction": share * stop}
