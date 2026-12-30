"""Fraction-based independent reconstruction of synthetic cost examples."""
from fractions import Fraction as F
from itertools import product
from math import ceil, floor
from pathlib import Path
from runpy import run_path
from collections import Counter


HERE = Path(__file__).resolve().parent
LOCAL = run_path(str(HERE / "bounds.py"))
minimum, quote_for, need = LOCAL["minimum"], LOCAL["quote_for"], LOCAL["need"]
MICRO = 10**6
RATE = F("61.29") / 1000  # microdollars per native unit
ALLOWANCE = 50_000
BRIDGE = 754_475
RENT = {165: BRIDGE, 170: 767_350}
FEES = {"standard": 21_000, "stress": 50_000}
FACTOR = {"standard": F(997, 1000) * F(998, 1000), "stress": F(997, 1000) * F(99, 100)}
SETUPS = ("reuse", "asset", "both", "asset_then_bridge")


def sell(units, price, kind):
    quote = floor(units * F(price, MICRO) * FACTOR[kind])
    return minimum(quote)


def required_price(units, target, kind, strict):
    required = floor(target) + 1 if strict else ceil(target)
    price = ceil(F(MICRO * quote_for(required), units) / FACTOR[kind])
    need(sell(units, price, kind) >= required > sell(units, price-1, kind), "inverse sale price")
    return price


def modeled_ok(plan, actual, charge):
    depth = {420000: 25000, 620000: 50000, 820000: 100000}[plan]
    slip_pct = F(1, 10) + F(100 * plan, MICRO * depth // 2 + plan)
    rate = F(997, 1000) * (1 - round(slip_pct, 5) / 100)
    return F(95,100) * actual <= (actual - charge) * rate**2 - charge <= actual


def one(plan, size, setup, kind):
    fee = RATE * FEES[kind]
    max_fee = RATE * ALLOWANCE
    held = RATE * (0 if setup == "reuse" else RENT[size] + BRIDGE * (setup == "both"))
    deferred = RATE * BRIDGE * (setup == "asset_then_bridge")
    reserve = RATE * 5_000_000
    available = 820_000 - max_fee
    need(420_000 <= available - reserve, "preliminary cap")
    before = min(plan, floor(available - reserve))
    ticket = min(plan, floor(available - RATE * (BRIDGE + RENT[size]))) if before < plan else before
    nominal_units = sell(plan, MICRO, kind)
    nominal_reverse = sell(nominal_units, MICRO, kind)
    charge = ceil(max_fee / 100) * 100
    screen = nominal_reverse - 2 * charge >= F(19, 20) * plan
    units = sell(ticket, MICRO, kind)
    reverse = sell(units, MICRO, kind)
    basis = ticket + fee + held
    fit = basis <= 820_000 and ticket >= 420_000
    enough = reverse - fee - max_fee >= F(19, 20) * ticket
    route = units >= F(97, 100) * ticket and reverse >= F(97, 100) * units
    margin = min(units, reverse, F(97, 100) * ticket) - max_fee - F(17, 20) * basis
    estimated = all(modeled_ok(plan, amount, charge) for amount in (plan, ticket))
    need(10000000 * RATE - held - fee >= 1150000 * RATE, "three fee slots")
    valid = fit and enough and route and screen and margin > 0 and estimated
    return dict(plan=plan, size=size, setup=setup, kind=kind,
                before=before, ticket=ticket, fee=fee, held=held, deferred=deferred,
                nominal_units=nominal_units, nominal_reverse=nominal_reverse,
                units=units, reverse=reverse, basis=basis, screen=screen, fit=fit,
                enough=enough, route=route, margin=margin, valid=valid, estimated=estimated,
                break_even=required_price(units, basis + fee + deferred, kind, False),
                first_gain=required_price(units, basis + fee + deferred, kind, True))


def grid():
    return [one(*args) for args in product((420000, 620000, 820000), RENT, SETUPS, FEES)]


PATHS = {
    "flat": (100,100,100),
    "hard_gap": (100,100,65),
    "one_target": (155,110,105),
    "thin_profit": (124,100,78),
    "rally_gap": (155,172,58),
    "rally_soft": (155,172,151),
    "rally_strong": (155,225,201),
    "absent_quote": (155,172,151),
    "absent_mark": (155,None,None),
    "failed_sale": (100,100,65),
    "size_floor": (155,172,151),
}


def breaks(g):
    base = g["ticket"] + 2 * g["fee"]
    rent = g["held"] + g["deferred"]
    targets = {"held": base + rent, "economic": base, "released": base + g["fee"] * bool(rent)}
    return {key: dict(minimum_micro=ceil(threshold), positive_micro=floor(threshold)+1,
                      price=required_price(g["units"],threshold,g["kind"],False),
                      positive_price=required_price(g["units"],threshold,g["kind"],True))
            for key,threshold in targets.items()}


def arm(g, path, once_at=None):
    if not g["valid"]:
        return {"status":"blocked", "remaining":0, "net":None}, None
    left, income, fees, rent = g["units"], 0, g["fee"], g["held"]
    tier, peak, final, status = 0, 0, None, "open"
    movements = []
    for i, cents in enumerate(PATHS[path], start=1):
        if once_at and once_at != i:
            continue
        if cents is None:
            status = "no_mark"
            continue
        status = "open"
        peak = max(peak, cents)
        # Multiply fractions through by the initial lot to avoid carry rounding.
        mark100 = cents * g["units"]
        hard = mark100 <= 85 * g["basis"]
        trail = tier > 0 and 10 * cents <= peak * 9
        if hard or trail:
            final = i
        if once_at or hard or trail:
            amount, threshold = left, None
        elif tier < 2 and mark100 >= (120 + 20 * tier) * g["basis"]:
            amount = max(left // 2, 1)
            threshold = F(6 + tier, 5) * amount * g["basis"] / g["units"]
        else:
            continue
        if path == "absent_quote" and i == 3:
            status = "no_quote"
            break
        payout = sell(amount, cents * 10000, g["kind"])
        need(payout >= F(97 * cents, 10000) * amount, "sale price band")
        if path == "size_floor" and payout < 420000:
            status = "no_quote"
            if threshold is not None:
                continue
            break
        new_rent = g["deferred"] if not income else 0
        if threshold is not None and payout - g["fee"] - new_rent < threshold:
            continue
        fees += g["fee"]
        if path == "failed_sale" and i == 3:
            status = "failed"
            break
        rent += new_rent
        left -= amount
        income += payout
        movements.append((i, amount, payout))
        if left == 0:
            status = "closed"
            break
        status = "open"
        tier += 1
        reserve = RATE * (1000000 + min(left, 3-tier) * ALLOWANCE)
        need(10_000_000 * RATE - fees - rent >= reserve, "profit sale reserve")
    need(10_000_000 * RATE - fees - rent >= RATE * 1_000_000, "last reserve")
    remaining_basis = g["basis"] * left / g["units"]
    change = income - g["ticket"] - fees - rent
    closed = left == 0
    return dict(status=status, remaining=left, sold_micro=income, fees=fees / RATE, rent=rent / RATE,
                spend_delta=change * MICRO, net=change * MICRO if closed else None,
                recovered_net=(change + rent - g["fee"] * bool(rent)) * MICRO if closed else None,
                realized=change + remaining_basis, movements=movements), final


def paths():
    for g in grid():
        for name in PATHS:
            staged, stop = arm(g, name)
            single, _ = arm(g, name, stop or 3)
            yield f'{g["kind"]}-{g["size"]}-{g["plan"]}-{g["setup"]}', name, staged, single


if __name__ == "__main__":
    rows = grid()
    for k in FEES:
        part = [row for row in rows if row["kind"] == k]
        print(k, {field: sum(row[field] for row in part) for field in ("fit", "screen", "enough", "route", "valid")})
    print(Counter((s["status"], u["status"]) for _, _, s, u in paths()))
    print(Counter((name, (s["net"] > u["net"]) - (s["net"] < u["net"])) for _,name,s,u in paths()
                  if s["net"] is not None and u["net"] is not None))
