"""One settled synthetic spot lot. All monetary inputs are integer nanodollars."""

MAX_OPENING = 8_000_000_000
ENTRY_CAP = 800_000_000
FILL_FIELDS = frozenset(("id", "qty", "gross", "platform", "network", "cash"))


def _unknown(reason):
    return dict(status="unknown", reason=reason, cash=None, realized=None, rent_held=None,
                spendable_change=None, spendable_status="unknown")


def _sign(amount):
    return "win" if amount > 0 else "loss" if amount < 0 else "flat"


def _fill_problem(fill, side, seen):
    if type(fill) is not dict or fill.keys() != FILL_FIELDS:
        return f"{side}_fields"
    name = fill["id"]
    if type(name) is not str or not name or name != name.strip():
        return f"{side}_id"
    if name in seen:
        return "duplicate_id"
    seen.add(name)
    for key in ("qty", "gross", "platform", "network", "cash"):
        value = fill[key]
        minimum = 0 if key in ("platform", "network") else 1
        if type(value) is not int or value < minimum:
            return f"{side}_{key}"
    charge = fill["platform"] + fill["network"]
    expected = fill["gross"] + (charge if side == "entry" else -charge)
    if expected != fill["cash"]:
        return f"{side}_cash_mismatch"
    return None


def reconcile(opening, deposit, rent_locked, rent_returned, entry, exits):
    """Cross-check settled fills, then post their cash amounts once.

    Rent locks with the purchase. Only a closed position can release rent in
    these examples. A positive external deposit occurs last. Neither can
    finance the entry. The caller authenticates the ordered fill list.
    """
    for key, value in (("opening", opening), ("deposit", deposit),
                       ("rent_locked", rent_locked), ("rent_returned", rent_returned)):
        if type(value) is not int or value < 0:
            return _unknown(key)
    if not 0 < opening <= MAX_OPENING:
        return _unknown("opening_limit")
    if rent_returned > rent_locked:
        return _unknown("unbacked_rent_return")
    if type(exits) not in (list, tuple):
        return _unknown("missing_exit_history")

    seen = set()
    problem = _fill_problem(entry, "entry", seen)
    if problem:
        return _unknown(problem)
    opening_cost = entry["cash"] + rent_locked
    if opening_cost > opening:
        return _unknown("insufficient_opening_cash")
    if opening_cost > ENTRY_CAP:
        return _unknown("all_in_entry_limit")

    sold = proceeds = sale_gross = 0
    platform, network = entry["platform"], entry["network"]
    for fill in exits:
        problem = _fill_problem(fill, "exit", seen)
        if problem:
            return _unknown(problem)
        sold += fill["qty"]
        if sold > entry["qty"]:
            return _unknown("oversold")
        proceeds += fill["cash"]
        sale_gross += fill["gross"]
        platform += fill["platform"]
        network += fill["network"]

    remaining = entry["qty"] - sold
    if remaining and rent_returned:
        return _unknown("rent_return_before_close")
    # Floor once across all sold units. The residual basis follows the open lot.
    basis_sold = entry["cash"] * sold // entry["qty"]
    realized = proceeds - basis_sold
    held = rent_locked - rent_returned
    ending = opening - opening_cost + proceeds + rent_returned + deposit
    change = ending - opening - deposit
    return dict(
        status="open" if remaining else _sign(realized),
        reason="units_remaining" if remaining else "settled",
        opening=opening, deposit=deposit, cash=ending,
        rent_locked=rent_locked, rent_returned=rent_returned, rent_held=held,
        entry_debit=entry["cash"], opening_cost=opening_cost,
        bought=entry["qty"], sold=sold, remaining=remaining,
        sale_gross=sale_gross, sale_proceeds=proceeds,
        basis_sold=basis_sold, basis_open=entry["cash"] - basis_sold,
        platform=platform, network=network, realized=realized,
        spendable_change=change, spendable_status="open" if remaining else _sign(change),
    )
