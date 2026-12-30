"""Reproduce PIP-267 from its question, without importing the operator's work."""
import hashlib
import json
import sys
from fractions import Fraction as Q
from pathlib import Path

HERE = Path(__file__).resolve().parent
INITIAL, PAY, MONTHS = 40_000, 4_000, 12
YEAR_END = INITIAL + MONTHS * PAY
INTERVAL = 10**24
ALL_UNITS = frozenset(range(INITIAL))


def require(check, msg="failed an independent invariant"):
    if not check:
        raise ValueError(msg)


def partition(*parts):
    """The caller supplies dollar IDs. A balance alone cannot identify reuse."""
    used = set()
    for part in parts:
        for unit in part:
            require(type(unit) is int and unit in ALL_UNITS, "unfunded dollar")
            require(unit not in used, "reused dollar")
            used.add(unit)
    require(used == ALL_UNITS, "missing dollar")
    return tuple(len(group) for group in parts)


def split(reserve_pct, locked_pct):
    for value in (reserve_pct, locked_pct):
        require(type(value) is int and 0 <= value <= 100, "invalid amount")
    cash_end = INITIAL * reserve_pct // 100
    public_start = cash_end + INITIAL * locked_pct // 100
    require(public_start <= INITIAL, "overcommitment")
    cash, stake, public = partition(
        range(cash_end), range(cash_end, public_start), range(public_start, INITIAL)
    )
    require(public > 0, "no finite return")
    return cash, stake, public


def negative_controls():
    # The first defect duplicates one dollar while dropping one other dollar,
    # passing a naive total budget check. The second silently injects outside cash.
    cases = [
        ("reused dollar", partition, [range(20_000), range(19_999, 39_999)]),
        ("unfunded dollar", partition, [range(1, 40_001)]),
        ("missing dollar", partition, [range(39_999)]),
        ("invalid amount", split, [-1, 5]),
        ("invalid amount", split, [10, True]),
        ("overcommitment", split, [95, 10]),
        ("no finite return", split, [80, 20]),
        ("no finite return", split, [100, 0]),
        ("no finite return", split, [0, 100]),
    ]
    verified = []
    for reason, test, inputs in cases:
        try:
            test(*inputs)
        except ValueError as exc:
            require(str(exc) == reason)
            verified.append({"probe": f"{test.__name__}{tuple(inputs)}", "rejected": reason})
        else:
            raise ValueError(f"accepted invalid case {inputs}")
    return verified


def threshold(test):
    # Independent search over net dollars recovered from the public investments.
    answer = next(x for x in range(YEAR_END + 1) if test(x))
    require(answer > 0 and not test(answer - 1))
    return answer


def pct(ratio):
    return float(round(100 * ratio, 12))


def dollars(amount):
    return float(round(amount, 2))


def choice(reserve_pct, locked_pct):
    cash, stake, public = split(reserve_pct, locked_pct)
    including_cost = threshold(lambda proceeds: cash + stake + proceeds >= YEAR_END)
    writeoff = threshold(lambda proceeds: (proceeds - public) - stake >= PAY * MONTHS)
    liquid = threshold(lambda proceeds: proceeds + cash >= YEAR_END)
    require(liquid == writeoff == including_cost + stake)
    require(including_cost - public == PAY * MONTHS)
    require(including_cost + cash == YEAR_END - stake)
    require(cash + liquid == YEAR_END)
    result = {
        "reserve_pct": reserve_pct, "locked_pct": locked_pct,
        "reserve_usd": cash, "locked_usd": stake, "public_usd": public,
        "available_at_cost_threshold_usd": cash + including_cost,
        "available_at_cash_threshold_usd": liquid + cash,
        "cost_book_at_cash_threshold_usd": cash + liquid + stake,
    }
    for name, net_sale in (("at_cost", including_cost), ("loss", writeoff), ("cash", liquid)):
        gain = net_sale - public
        exact_return = Q(gain, public)
        require(public * (1 + exact_return) == net_sale)
        result[f"public_sale_{name}_usd"] = net_sale
        result[f"gain_{name}_usd"] = gain
        result[f"{name}_pct"] = pct(exact_return)
    return result


def monthly_bounds(opening):
    # Search for adjacent return points that bracket the year-end target.
    low, high = 0, INTERVAL
    goal = (opening + MONTHS * PAY) * INTERVAL**MONTHS
    while high - low > 1:
        mid = (low + high) // 2
        if opening * (INTERVAL + mid)**MONTHS < goal:
            low = mid
        else:
            high = mid
    require(opening * (INTERVAL + low)**MONTHS < goal <= opening * (INTERVAL + high)**MONTHS)
    return Q(low, INTERVAL), Q(high, INTERVAL)


def draw_path(opening, rate):
    balance = opening
    for _ in range(MONTHS):
        balance = balance * (1 + rate) - PAY
        require(balance >= 0, "a promised payment was missed")
    return balance


def growth(opening):
    low, high = monthly_bounds(opening)
    required_to_pay = Q(PAY, opening)
    require(pct(low) == pct(high))
    require(draw_path(opening, required_to_pay) == opening)
    require(draw_path(opening, required_to_pay - Q(1, INTERVAL)) < opening)
    after_low, after_high = (draw_path(opening, r) for r in (low, high))
    require(dollars(after_low) == dollars(after_high) < opening)
    require(dollars(opening * low) == dollars(opening * high) < PAY)
    return {
        "opening_usd": opening,
        "reinvest_close_usd": opening + PAY * MONTHS,
        "annual_pct": pct(Q(PAY * MONTHS, opening)),
        "reinvest_monthly_pct": pct(low),
        "payout_monthly_pct": pct(required_to_pay),
        "payout_effective_annual_pct": pct((1 + required_to_pay)**MONTHS - 1),
        "first_month_reinvest_gain_usd": dollars(opening * low),
        "close_with_draws_at_reinvest_rate_usd": dollars(after_low),
        "principal_consumed_at_reinvest_rate_usd": dollars(opening - after_low),
        "close_with_draws_at_payout_rate_usd": opening,
        "total_draws_at_payout_rate_usd": PAY * MONTHS,
    }


def timing_test():
    # With no withdrawals, this and the smooth path have identical final balances.
    gains = [0] * (MONTHS - 1) + [PAY * MONTHS]
    balance, payments = INITIAL, []
    for gain in gains:
        balance += gain
        draw = min(PAY, max(balance - INITIAL, 0))
        payments.append(draw)
        balance -= draw
    require(sum(payments) == PAY and balance + sum(payments) == YEAR_END)
    return {
        "monthly_gains_usd": gains,
        "payments_without_using_principal_usd": payments,
        "missed_payments": payments.count(0),
        "close_after_permitted_draws_usd": balance,
        "close_without_draws_usd": balance + sum(payments),
    }


def local_examples():
    # Only arithmetic on published examples in prior team documents.
    # No conversion charges here and no assertion about personal availability.
    reference = Q("3.3270")
    cap = Q("83641.09")
    cases = []
    for fx in (reference, Q("3.50")):
        exact = cap / fx
        cents = int(exact * 100)
        require(Q(cents, 100) * fx <= cap < Q(cents + 1, 100) * fx)
        cases.append({
            "ils_per_usd": float(fx),
            "source_rate": "PIP-258 2026-12-28 reference" if fx == reference else "PIP-259 invented",
            "unused_cap_example_ils": float(cap),
            "usd_equivalent_display": dollars(exact),
            "usd_cents_rounded_down_display": dollars(Q(cents, 100)),
            "unassigned_usd_equivalent_display": dollars(INITIAL - exact),
            "usd_equivalent_rounds_above_cap": round(exact, 2) * fx > cap,
        })
    ticket = 400 * reference
    single_limit, rolling_limit = 11_900, 23_800
    require(10 * ticket > single_limit and 10 * ticket < rolling_limit)
    require(20 * ticket > rolling_limit)
    return {
        "assumptions": "Pure currency translation. No conversion cost or prior commitments in examples. Personal room unknown.",
        "illustrative_wrappers": cases,
        "reference_40k_ils": dollars(INITIAL * reference),
        "reference_8_ils": dollars(8 * reference),
        "startup_test": {
            "source": "PIP-264 independent statutory review, 2026 ordinary example. PIP-265 hypothetical checks.",
            "ils_per_usd": float(reference),
            "one_investment_limit_ils": single_limit,
            "rolling_12_month_limit_ils": rolling_limit,
            "one_400_usd_ticket_ils": dollars(ticket),
            "ten_400_usd_tickets_ils": dollars(ticket * 10),
            "single_4000_usd_excess_ils": dollars(ticket * 10 - single_limit),
            "ten_ticket_rolling_space_ils": dollars(rolling_limit - ticket * 10),
            "twenty_ticket_rolling_excess_ils": dollars(ticket * 20 - rolling_limit),
        },
    }


def build():
    records = [choice(r, s) for r in (0, 10, 20, 50) for s in (0, 5, 10, 20)]
    comparisons = 0
    for a in records:
        for b in records:
            if a["reserve_pct"] <= b["reserve_pct"] and a["locked_pct"] <= b["locked_pct"] and a != b:
                require(all(a[k] < b[k] for k in ("at_cost_pct", "cash_pct", "loss_pct")))
                comparisons += 1
    return {
        "case": "PIP-267 independent reconstruction, 2026-12-29 UTC",
        "units": "USD except where specified. All _pct fields are percentage points, so 120 denotes 120%.",
        "assumptions": "No inflation, deposits, interest on cash or private distributions. Returns net of modeled costs before personal tax.",
        "choices": records,
        "growth": [growth(v) for v in (40_000, 80_000, 160_000, 400_000, 800_000)],
        "challenge": {
            "strict_monotonic_comparisons": comparisons,
            "one_dollar_below_fails": 3 * len(records),
            "rejected_ledger_errors": negative_controls(),
            "final_month_only_gain": timing_test(),
            "local": local_examples(),
        },
    }


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def encoded(data):
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode()


def seal_or_check(path, expected, freeze):
    if freeze:
        with path.open("xb") as handle:
            handle.write(expected)
    require(path.read_bytes() == expected, f"frozen file mismatch in {path.name}")


def main():
    require(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and __debug__)
    require(sys.argv[1:] in ([], ["--freeze"]))
    freeze = bool(sys.argv[1:])
    output = HERE / "Reference.json"
    result = build()
    seal_or_check(output, encoded(result), freeze)
    sources = ["Scope.md", "reconstruct.py", "../../opportunities/Plan.md", "../../../../PLAN.md",
               "../time_to_income/README.md", "../il_savings/README.md", "../il_liquidity/README.md",
               "../il_startups/independent/Review.md", "../venture_portfolio/Plan.md"]
    manifest = {"inputs": {s: digest(HERE / s) for s in sources}, "output": {output.name: digest(output)}}
    # Frozen external source hashes remain historical if a team edits its report.
    receipt = HERE / "Freeze.json"
    if not freeze:
        snapshot = json.loads(receipt.read_text(encoding="utf-8"))
        for name in sources:
            old_hash = snapshot["inputs"][name]
            if name.startswith("../") and old_hash != manifest["inputs"][name]:
                print(f"Historical source has changed since freeze: {name}")
                manifest["inputs"][name] = old_hash
    seal_or_check(receipt, encoded(manifest), freeze)
    print("Verified 16 choices, 5 growth rows, 48 $1 threshold checks, 9 bad ledgers")
    print("Reference.json", digest(output))


if __name__ == "__main__":
    main()
