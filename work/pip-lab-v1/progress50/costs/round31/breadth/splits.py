"""PIP-342. Conditional one-buy, one-sale fee sensitivities.

Sources relative to work/pip-lab-v1:
  fee_model/README.md, "Three distinct amounts" and "If no deposit is required"
  teams/fee_message_check/Scope.md, construction 1-3
  teams/fee_message_check/Review.md, "Fee evidence and limits" and challenge 2

The scanner ceiling is 50,000 lamports per side. The saved message model
assumes a single 5,000-lamport signature, no extra signature checks and
800,000 requested compute units at 20,000 micro-lamports per unit. This
implies 16,000 priority plus 5,000 base. Neither fee has been observed here.
The saved study used ceiling, lower_entry and lower_both. lower_exit is a
new reversed cash sensitivity. The opening test still reserves 50,000 for
exit and sizing keeps its original allowance. No profile revises either.
"""

from fractions import Fraction


def profiles():
    """Return (entry, exit) payments in lamports, conditional on each scenario."""
    return {
        "ceiling": (50_000, 50_000),
        "lower_entry": (21_000, 50_000),
        "lower_exit": (50_000, 21_000),
        "lower_both": (21_000, 21_000),
    }


def cash(price, sale, rent, entry, exit_fee):
    """Return ending spendable funds and economic net, both in exact micro-USD.

    Price is a positive Fraction of USD per SOL held fixed on both sides.
    Sale is the gross receipt in whole micro-USD. Rent and both fees are
    lamports. Rent remains locked. No refund, extra payment or fill is inferred.
    """
    if type(price) is not Fraction or price <= 0:
        raise ValueError("price must be a positive Fraction")
    if any(type(n) is not int or n < 0 for n in (sale, rent, entry, exit_fee)):
        raise ValueError("sale, rent and fees must be nonnegative integers")
    micro_per_lamport = price / 1_000
    net = sale - 500_000 - (entry + exit_fee) * micro_per_lamport
    spendable = 8_000_000 + net - rent * micro_per_lamport
    return spendable, net


def check():
    """Count named synthetic checks. No message fee or sale is measured."""
    fees = profiles()
    priority = (800_000 * 20_000 + 999_999) // 1_000_000
    model = 5_000 + priority
    price = Fraction(60)
    # At $60/SOL a 71,000-lamport pair costs exactly 4,260 micro-USD.
    split = cash(price, 504_260, 0, *fees["lower_entry"])
    reverse = cash(price, 504_260, 0, *fees["lower_exit"])
    locked = cash(price, 504_260, 1_521_825, *fees["lower_entry"])
    # Only the entry fee changes in the opening calculation. The exit
    # allowance stays 50,000, even for the reversed sensitivity.
    def opening_recovery(name):
        return 479_260 - (fees[name][0] + 50_000) * price / 1_000

    checks = {
        "conditional priority and base": priority == 16_000 and model == 21_000,
        "paired assumptions": fees == {
            "ceiling": (50_000, 50_000), "lower_entry": (model, 50_000),
            "lower_exit": (50_000, model), "lower_both": (model, model),
        },
        "ceiling cash": cash(price, 504_260, 0, *fees["ceiling"]) == (7_998_260, -1_740),
        "both lower": cash(price, 504_260, 0, *fees["lower_both"]) == (8_001_740, 1_740),
        "mixed break-even": split == (8_000_000, 0),
        "reversed payment timing": split == reverse,
        "opening allowance retained": (
            opening_recovery("lower_entry"), opening_recovery("lower_exit")
        ) == (475_000, 473_260),
        "locked rent": locked == (Fraction(15_817_381, 2), 0),
        "fractional price": cash(Fraction(121, 2), 504_296, 0, *fees["lower_exit"])
        == (Fraction(16_000_001, 2), Fraction(1, 2)),
        "exact output types": all(type(n) is Fraction for n in split + reverse + locked),
    }
    for label, ok in checks.items():
        if not ok:
            raise AssertionError(label)
    return len(checks)
