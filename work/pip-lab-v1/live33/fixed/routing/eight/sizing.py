"""Anonymous synthetic arithmetic only. No reader, plan mutation, or acceptance signal."""
from dataclasses import dataclass
from decimal import Context, Decimal, localcontext


def synthetic_profile():
    """One closed, invented initial condition. It cannot represent a scanner account."""
    return dict(study="balance8-fixed-40-synthetic", mode="synthetic", roster="original",
                risk_mode="balance_no_pause", capital_exact="8.00", equity_micro_usd=8_000_000,
                cash_micro_usd=8_000_000, positions=0, pending=False, connected=False,
                armed=False, authorized=False)


@dataclass(frozen=True, slots=True)
class SyntheticSize:
    study: str
    input_micro_usdc: int
    nominal_usdc: Decimal
    assumed_usd_per_usdc: Decimal
    marked_usd: Decimal
    minimum_shortfall_usd: Decimal
    conservative_debit_usd: Decimal
    allocation_room_before_costs_usd: Decimal
    required_net_return_usd: Decimal


def size_case(profile, *, raw, native_raw, rate):
    """Describe a fictional 400000-unit row only when its native amount agrees.

    Inputs are assumptions. This function cannot prove a quote, eligibility, plan
    provenance, approval, fill or cost. A below-minimum mark remains a visible
    arithmetic shortfall. Missing or conflicting inputs have no replacement path.
    """
    expected = synthetic_profile()
    if (type(profile) is not dict or any(type(k) is not str for k in profile)
            or profile.keys() != expected.keys()
            or any(type(profile[k]) is not type(v) or profile[k] != v
                   for k, v in expected.items())):
        return None
    if (type(raw) is not int or type(native_raw) is not int or raw != native_raw or raw != 400_000
            or type(rate) is not Decimal or not rate.is_finite()
            or not Decimal(".995") <= rate <= Decimal("1.005")):
        return None
    canonical = Decimal(str(float(rate)))
    if canonical != rate:
        return None
    rate = canonical
    with localcontext(Context(prec=96)):
        capital = Decimal(profile["capital_exact"])
        minimum = capital * Decimal(".05")
        maximum = capital * Decimal(".10")
        nominal = Decimal(raw) / 1_000_000
        if nominal != minimum:
            return None
        marked = nominal * rate
        debit = max(nominal, marked)
        return SyntheticSize(expected["study"], raw, nominal, rate, marked,
                             max(Decimal(0), minimum - marked), debit, maximum - debit,
                             debit * Decimal(".95"))
