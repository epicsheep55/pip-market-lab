"""PIP-52, integer arithmetic for invented examples. No input interface or app imports."""
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
USD, MICRO, LAMPORT = 10**12, 10**6, 61_290  # in trillionths of USD
INITIAL_CASH, INITIAL_NATIVE = 7_667_100, 10_000_000
EQUITY = INITIAL_CASH * MICRO + INITIAL_NATIVE * LAMPORT
MIN, CAP = 420_000, min(820_000, EQUITY // (10 * MICRO))
GAS_CAP, GAS_LEFT = 50_000, 1_000_000
RENT = {165: 754_475, 170: 767_350}
SCENARIOS = {"standard": (21_000, 20), "stress": (50_000, 100)}
DEPTH = {420_000: 25_000, 620_000: 50_000, 820_000: 100_000}
SETUPS = ("reuse", "asset", "both", "asset_then_bridge")
PATHS = {
    "flat": (100, 100, 100), "hard_gap": (100, 100, 65), "one_target": (155, 110, 105),
    "thin_profit": (124, 100, 78), "rally_gap": (155, 172, 58),
    "rally_soft": (155, 172, 151), "rally_strong": (155, 225, 201),
    "absent_quote": (155, 172, 151), "absent_mark": (155, None, None),
    "failed_sale": (100, 100, 65), "size_floor": (155, 172, 151),
}


def check(value, message="failed identity"):
    if not value:
        raise ValueError(message)


def up(n, d):
    return -(-n // d)


def even(n, d):
    whole, rem = divmod(n, d)
    return whole + int(2 * rem > d or (2 * rem == d and whole % 2))


def impact_ok(bp):
    return type(bp) is int and 0 <= bp <= 100


def output(units, price, bp):
    # For a buy at $1 the input is cash atoms and output token atoms.
    check(impact_ok(bp) and price > 0 and units > 0)
    quote = units * price * 9970 * (10_000 - bp) // (MICRO * 10**8)
    return quote, up(quote * 9925, 10_000)


def price_ok(units, price, quote, minimum):
    return (0 < minimum <= quote and 97 * units * price <= 100 * minimum * MICRO
            and 100 * quote * MICRO <= 103 * units * price)


def inverse_price(required, units, impact):
    # ceil(q*9925/10000) >= T iff q*9925 > (T-1)*10000.
    min_quote = (required - 1) * 10_000 // 9925 + 1
    price = up(min_quote * MICRO * 10**8, units * 9970 * (10_000 - impact))
    check(output(units, price - 1, impact)[1] < required <= output(units, price, impact)[1])
    return price


def threshold(debit, units, impact):
    first, positive = up(debit, MICRO), debit // MICRO + 1
    return dict(minimum_micro=first, positive_micro=positive,
                price=inverse_price(first, units, impact),
                positive_price=inverse_price(positive, units, impact))


def estimate_ok(principal, plan):
    # Original slippage estimate in units of 0.00001 percentage points.
    # 100 A / (D / 2 + A) + 0.10, with D in dollars and A in microdollars.
    slip = 10_000 + even(20_000_000 * plan, DEPTH[plan] * MICRO + 2 * plan)
    factor, denom = 997 * (10**7 - slip), 10**10
    return (MIN <= principal <= CAP and slip <= 100_000
            and 100 * (principal - 3100) * factor**2 >= (95 * principal + 310_000) * denom**2)


def sizing_enabled(ticket, ceiling, lamport):
    return ticket * MICRO + 5_050_000 * lamport <= ceiling * MICRO


def room(native, fee, rent, slots):
    return native - fee - rent >= GAS_LEFT + GAS_CAP * slots


def case(schedule, size, plan, setup):
    fee, impact = SCENARIOS[schedule]
    deposits = RENT[size] + RENT[165]
    early = (CAP * MICRO - 5_050_000 * LAMPORT) // MICRO
    measured = (CAP * MICRO - (deposits + GAS_CAP) * LAMPORT) // MICRO
    p = min(plan, measured if early < plan else early)
    rent = {"reuse": 0, "both": deposits}.get(setup, RENT[size])
    later = RENT[165] if setup == "asset_then_bridge" else 0
    basis = p * MICRO + (fee + rent) * LAMPORT
    nominal_tokens = output(plan, MICRO, impact)[1]
    nominal_reverse = output(nominal_tokens, MICRO, impact)[1]
    buy_quote, bought = output(p, MICRO, impact)
    reverse_quote, reverse = output(bought, MICRO, impact)
    mark = min(bought * MICRO, 97 * p * 10_000, reverse * MICRO)
    margin100 = 100 * (mark - GAS_CAP * LAMPORT) - 85 * basis
    failures = []
    for reason, ok in (
        ("reserve", sizing_enabled(MIN, CAP, LAMPORT) and room(INITIAL_NATIVE, fee, rent, 3)),
        ("size", MIN <= p <= plan <= CAP and basis <= CAP * MICRO and p <= INITIAL_CASH),
        ("estimate", estimate_ok(plan, plan) and estimate_ok(p, plan)),
        ("screen95", 100 * (nominal_reverse - 6200) >= 95 * plan),
        ("band", price_ok(p, MICRO, buy_quote, bought)
         and price_ok(bought, MICRO, reverse_quote, reverse)),
        ("return95", 100 * (reverse * MICRO - (fee + GAS_CAP) * LAMPORT) >= 95 * p * MICRO),
        ("strict85", margin100 > 0),
    ):
        if not ok:
            failures.append(reason)
    total_rent = rent + later
    debit = p * MICRO + 2 * fee * LAMPORT
    limits = {key: threshold(cost, bought, impact) for key, cost in (
        ("held", debit + total_rent * LAMPORT), ("economic", debit),
        ("released", debit + (fee * LAMPORT if total_rent else 0)))}
    return dict(id=f"{schedule}-{size}-{plan}-{setup}", schedule=schedule, size=size,
                plan=plan, setup=setup, principal=p, entry_rent=rent, exit_rent=later,
                fee=fee, impact=impact, bought=bought, reverse=reverse, opening=basis,
                margin100=margin100, failures=failures, break_even=limits,
                nominal_reverse=nominal_reverse, unmeasured_ceiling=early,
                measured_ceiling=measured)


def signal(mark, basis, high, tier):
    # Use the value of the original units for both sides of each proportional test.
    if mark * 100 <= 85 * basis:
        return "hard"
    if tier and mark * 10 <= high * 9:
        return "trail"
    if tier == 0 and mark * 10 >= basis * 12:
        return "first"
    if tier == 1 and mark * 10 >= basis * 14:
        return "second"
    return "hold"


def profit_ok(net, original, sold_units, basis, multiplier):
    return net * original * 10 >= basis * sold_units * multiplier


def arm(c, path, force=None):
    p, q, f, bp = (c[k] for k in ("principal", "bought", "fee", "impact"))
    bought = not c["failures"]
    remaining = q if bought else 0
    fees, rent = (f, c["entry_rent"]) if bought else (0, 0)
    sale_cost, sales, tier, sold, high = 0, 0, 0, 0, p * MICRO
    state = "open" if bought else "blocked"
    observations, stop_step = [], None
    for step, cents in enumerate(PATHS[path], 1):
        if not remaining or (force and step > force):
            break
        if force and step != force:
            continue
        obs = dict(step=step, price=None if cents is None else cents * 10_000,
                   sold_raw=0, proceeds_micro=None, fee=0, rent=0)
        observations.append(obs)
        price = obs["price"]
        if price is None:
            state = obs["outcome"] = "no_mark"
            continue
        state = "open"
        mark = q * price
        high = max(high, mark)
        action = "forced" if force else signal(mark, c["opening"], high, tier)
        obs["action"] = action
        if action == "hold":
            obs["outcome"] = "hold"
            continue
        if action in ("hard", "trail") and stop_step is None:
            stop_step = step
        partial = action in ("first", "second")
        raw = max(1, remaining // 2) if partial else remaining
        obs["requested_raw"] = raw
        if path == "absent_quote" and step == 3:
            state = obs["outcome"] = "no_quote"
            continue
        quote, minimum = output(raw, price, bp)
        check(price_ok(raw, price, quote, minimum))
        if path == "size_floor" and minimum < 420_000:
            state = "no_quote"
            obs["outcome"] = "illustrative_floor"
            continue
        obs["minimum_micro"] = minimum
        setup = c["exit_rent"] if sales == 0 else 0
        slots = min(remaining - raw, 2 - tier) if partial else 0
        net = minimum * MICRO - (setup + f) * LAMPORT
        if not room(INITIAL_NATIVE - rent - fees, f, setup, slots):
            obs["outcome"] = "reserve_block"
            continue
        if partial and not profit_ok(net, q, raw, c["opening"], 12 if action == "first" else 14):
            obs["outcome"] = "below_net_target"
            continue
        fees += f
        obs["fee"] = f
        if path == "failed_sale" and step == 3:
            state = obs["outcome"] = "failed"
            break
        obs.update(sold_raw=raw, proceeds_micro=minimum, rent=setup, outcome="fill")
        rent += setup
        sales += 1
        sale_cost += (setup + f) * LAMPORT
        remaining -= raw
        sold += minimum
        tier += int(partial and remaining > 0)
        if remaining == 0:
            state = "closed"
            break
    net_delta = (sold - (p if bought else 0)) * MICRO - (fees + rent) * LAMPORT
    cash = INITIAL_CASH + sold - (p if bought else 0)
    native = INITIAL_NATIVE - fees - rent
    check(cash * MICRO + native * LAMPORT == EQUITY + net_delta)
    closed = state == "closed"
    recovered = net_delta + ((rent - f) * LAMPORT if rent else 0)
    if rent:
        check(room(native, f, 0, 0))
    # Exact proportional basis, expressed as a numerator over original token units.
    realized_n = net_delta * q + remaining * c["opening"] if bought else 0
    if bought:
        check(realized_n == (sold * MICRO - sale_cost - (f * LAMPORT if state == "failed" else 0)) * q
              - (q - remaining) * c["opening"])
    return dict(status=state, remaining=remaining, sold_micro=sold, sales=sales,
                fees=fees, rent=rent, spend_delta=net_delta, cash_micro=cash, native=native,
                realized_n=realized_n, realized_d=q if bought else 1,
                net=net_delta if closed else None, recovered_net=recovered if closed else None,
                economic_net=net_delta + rent * LAMPORT if closed else None,
                below_eight=(EQUITY + net_delta < 8 * USD) if closed else None,
                events=observations, stop_step=stop_step)


def compare(c, name):
    staged = arm(c, name)
    at = staged["stop_step"] or 3
    single = arm(c, name, force=at)
    paired = staged["net"] is not None and single["net"] is not None
    return dict(id=c["id"], path=name, forced_step=at, staged=staged, single=single,
                difference=staged["net"] - single["net"] if paired else None)


def main():
    frozen = json.loads((HERE / "Frozen.json").read_text(encoding="utf-8-sig"))
    check(frozen == run_path(str(HERE / "freeze.py"))["manifest"](), "Frozen data or protocol changed")
    grid = [case(*args) for args in product(SCENARIOS, RENT, DEPTH, SETUPS)]
    paths = [compare(c, name) for c, name in product(grid, PATHS)]
    permitted = [c for c in grid if not c["failures"]]
    pairs = [row["difference"] for row in paths if row["difference"] is not None]
    summary = dict(synthetic_only=True, cases=len(grid), paths=len(paths),
                   passed=dict(Counter(c["schedule"] for c in permitted)),
                   blocked_reasons=dict(Counter(reason for c in grid for reason in c["failures"])),
                   staged=dict(Counter(r["staged"]["status"] for r in paths)),
                   single=dict(Counter(r["single"]["status"] for r in paths)),
                   paired=len(pairs), higher=sum(x > 0 for x in pairs),
                   lower=sum(x < 0 for x in pairs), equal=pairs.count(0))
    files = [("grid.json", grid), ("paths.json", paths), ("summary.json", summary)]
    for name, record in files:
        encoded = (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode()
        if sys.argv[1:] == ["--record"]:
            with (HERE / name).open("xb") as file:
                file.write(encoded)
        else:
            check((HERE / name).read_bytes() == encoded, name + " mismatch")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
