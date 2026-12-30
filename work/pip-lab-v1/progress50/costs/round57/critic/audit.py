"""PIP-416. Independent integer valuation in a common subdivision of microdollars."""
from fractions import Fraction as F
from itertools import product
import json
from math import lcm


CASES = tuple(product(("token", "usd"), (165, 170), ("none", "present", "new"),
                      (21_000, 50_000), (50_000,)))


def _first(test):
    """Least signed integer satisfying a monotone lower-bound test."""
    lo, hi = -1, 1
    while test(lo):
        lo *= 2
    while not test(hi):
        hi *= 2
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if test(mid):
            hi = mid
        else:
            lo = mid
    assert not test(hi - 1) and test(hi)
    return hi


def _last(test):
    return _first(lambda n: not test(n)) - 1


def _recompute(case, sol, usdc, rents):
    kind, size, bridge, entry, exit_fee = case
    assert case in CASES and sol > 0 and usdc > 0
    # A unit is 1/scale of a microdollar. Multiples are exact, including
    # when the rates lie on opposite sides of the conservative conversion.
    scale = lcm(1000 * sol.denominator, usdc.denominator)
    coin, lam = int(scale * usdc), int(scale * sol / 1000)
    assert lam > 0 and coin > 0
    receive = min(coin, scale)
    p = 500_000 if kind == "token" else _last(lambda n: n * coin <= 500_000 * scale)
    rent = rents[size] + (rents[165] if bridge == "new" else 0)
    principal_debit = p * max(scale, coin)
    floor_ok = p * receive >= 420_000 * scale
    cap = 620_000 * scale

    def debit(total):
        return principal_debit + total * lam

    def clears95(back, e, x):
        return 20 * (back * receive - (e + x) * lam) >= 19 * principal_debit

    def mark_ok(total, x):
        return 97 * p * receive - 100 * x * lam > 85 * debit(total)

    def proceeds_ok(back, total, x):
        return 20 * (back * receive - x * lam) > 17 * debit(total)

    def allowed(back, e, x, r):
        return (floor_ok and debit(r + e) <= cap and clears95(back, e, x)
                and proceeds_ok(back, r + e, x) and mark_ok(r + e, x))

    cash_total = _last(lambda total: debit(total) <= cap)
    open_total = _last(lambda total: mark_ok(total, exit_fee))
    need95 = _first(lambda b: clears95(b, entry, exit_fee))
    opening = _first(lambda b: proceeds_ok(b, rent + entry, exit_fee))
    # At B=P the sale can no longer increase the capped mark. A very large
    # B also clears the 95% minimum, without needing to invert that condition.
    possible = allowed(max(p, need95), entry, exit_fee, rent)
    free_possible = allowed(max(p, need95), 0, 0, rent)
    required = e_more = x_more = r_more = None
    if possible:
        required = _first(lambda b: allowed(b, entry, exit_fee, rent))
        e_more = _last(lambda n: allowed(required, entry + n, exit_fee, rent))
        x_more = _last(lambda n: allowed(required, entry, exit_fee + n, rent))
        r_more = _last(lambda n: allowed(required, entry, exit_fee, rent + n))
        assert min(e_more, x_more, r_more) >= 0

    def replace(released):
        return _first(lambda b: b * receive + released * lam - exit_fee * lam >= debit(rent + entry))

    return dict(principal=p, rent=rent, cash_total=cash_total, open_total=open_total,
                joint_room=min(cash_total, open_total)-rent-entry, need95=need95,
                opening=opening, required=required, possible=possible,
                recover_locked=replace(0), recover_released=replace(rent),
                free_possible=free_possible, extra_entry=e_more, extra_exit=x_more, extra_deposit=r_more)


def _verify(rows, sol, usdc, rents, cases):
    seen = set()
    fields = 0
    for row in rows:
        key = tuple(row[k] for k in ("kind", "size", "bridge", "entry", "exit"))
        assert tuple(map(type, key)) == (str, int, str, int, int)
        assert key in cases and key not in seen, ("unexpected or duplicate", key)
        seen.add(key)
        expected = _recompute(key, sol, usdc, rents)
        for k, v in expected.items():
            assert type(row[k]) is type(v) and row[k] == v, (key, k, row[k], v)
            fields += 1
    assert seen == set(cases), "incomplete case grid"
    return {"cases": len(seen), "fields": fields}


def check(size_dir, rows):
    prices = json.loads((size_dir / "Prices.json").read_bytes(), parse_float=F)
    data = json.loads((size_dir / "Rents.json").read_bytes())["records"]
    rents = {d["size"]: d["lamports"] for d in data}
    assert len(data) == 2 and rents.keys() == {165, 170}
    assert all(type(v) is int and v > 0 for v in rents.values())
    return _verify(rows, F(prices["sol"]["price"]), F(prices["usdc"]["price"]), rents, CASES)


def tests():
    """Invented values only. Compare direct dollar witnesses and deliberate mutations."""
    case = ("token", 165, "present", 50_000, 50_000)
    terms = dict(kind="token", size=165, bridge="present", entry=50_000, exit=50_000)
    # At 60 dollars/SOL and par the debit is 563000. A sale of 481550
    # less 3000 equals 478550 exactly, failing the strict opening comparison.
    expected = dict(principal=500_000, rent=1_000_000, cash_total=2_000_000,
                    open_total=1_117_647, joint_room=67_647, need95=481_000,
                    opening=481_551, required=481_551, possible=True,
                    recover_locked=566_000, recover_released=506_000, free_possible=True,
                    extra_entry=19, extra_exit=16, extra_deposit=19)
    row = terms | expected
    params = (F(60), F(1), {165: 1_000_000, 170: 1_020_000})
    assert _verify([row], *params, [case]) == {"cases": 1, "fields": 15}
    assert _recompute(("token", 165, "none", 50_000, 50_000), *params) == expected
    blocked = _recompute(("token", 165, "new", 50_000, 50_000), *params)
    assert blocked["joint_room"] < 0 and not blocked["possible"] and not blocked["free_possible"]
    assert all(blocked[k] is None for k in ("required", "extra_entry", "extra_exit", "extra_deposit"))
    tight = _recompute(case, F(50), F(1), {165: 1_350_000, 170: 1_360_000})
    assert tight["free_possible"] and not tight["possible"]
    converted = _recompute(("usd", 170, "none", 21_000, 50_000), F(60), F(".999"), params[2])
    assert converted["principal"] == 500_500 and converted["rent"] == 1_020_000
    invalid = [[row, row], [], [row | {"entry": F(50_000)}]]
    for k, value in expected.items():
        altered = not value if type(value) is bool else value + 1
        invalid.append([row | {k: altered}])
    for proposal in invalid:
        try:
            _verify(proposal, *params, [case])
        except AssertionError:
            continue
        raise AssertionError(("undetected mutation", proposal))
    return 6 + len(invalid)
