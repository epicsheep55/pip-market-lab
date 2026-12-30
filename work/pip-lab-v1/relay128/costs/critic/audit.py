"""PIP-438 independent decimal boundary checks on fixed hypothetical conditions."""
from decimal import Decimal as D, localcontext
from itertools import product
import json


def _first(test):
    """Directly bracket the least satisfying integer, including a negative one."""
    low, high = -1, 1
    while test(low):
        low *= 2
    while not test(high):
        high *= 2
    while high - low > 1:
        trial = (low + high) // 2
        if test(trial):
            high = trial
        else:
            low = trial
    assert test(high) and not test(high - 1)
    return high


def _last(test):
    return _first(lambda n: not test(n)) - 1


def _positive_integer(x):
    if type(x) is not int or x <= 0:
        raise ValueError("Unresolved whole-unit input")
    return x


CASES = tuple(product((500, 750, 1000), (165, 170), ("absent", "present", "new")))


def _case(key, sol, usdc, rents):
    tier, size, bridge = key
    if key not in CASES or type(tier) is not int or type(size) is not int:
        raise ValueError("Unresolved size, tier or bridge")
    if (not all(type(x) is D and x.is_finite() for x in (sol, usdc))
            or not D(".01") <= sol <= D("100000") or not D(".995") <= usdc <= D("1.005")):
        raise ValueError("Unresolved conversion")
    target = 8_000_000 * tier // 10_000
    target_rent = _positive_integer(rents.get(size))
    bridge_rent = _positive_integer(rents.get(165))
    reserved = target_rent + bridge_rent
    if reserved > 5_000_000:
        raise ValueError("Reserve outside supported range")

    with localcontext() as ctx:
        ctx.prec = 96
        unit, buy, sell = sol / 1000, max(usdc, D(1)), min(usdc, D(1))
        fee = 50_000
        deposit = target_rent + (bridge_rent if bridge == "new" else 0)

        def debit(q, rent=deposit, extra=0):
            return q*buy + (fee + rent + extra)*unit

        def opens(q, add_buy=0, add_sale=0):
            # No division or rounded conversion. A strict equality is a refusal.
            return 97*q*sell - 100*(fee+add_sale)*unit > 85*debit(q, deposit, add_buy)

        floor_units = _first(lambda q: q*sell >= 400_000)
        raw_target = _last(lambda q: q*usdc <= target)
        preliminary = _last(lambda q: debit(q, 5_000_000) <= 800_000)
        if preliminary < floor_units:
            raise ValueError("Initial broad reserve failed")
        ceiling = preliminary
        if preliminary < raw_target:
            ceiling = _last(lambda q: debit(q, reserved) <= 800_000)
        p = min(max(raw_target, floor_units), ceiling)
        maximum = _last(lambda q: debit(q) <= 800_000)
        strict = _first(opens)
        minimum = max(strict, floor_units)
        assert floor_units <= p <= maximum

        def room(left, right):
            # Additional signed lamports describe distance, not an allowable
            # new fee. Each branch charges only the specified leg(s).
            return _last(lambda n: debit(p, deposit, n*left) <= 800_000
                         and opens(p, n*left, n*right))

        entry, sale, both = room(1, 0), room(0, 1), room(1, 1)
        possible = minimum <= p <= maximum
        assert (entry >= 0) == (sale >= 0) == (both >= 0) == possible

        def recovery_ok(back):
            return 20*(back*sell - 2*fee*unit) >= 19*p*buy

        def opening_ok(back):
            gross = min(100*back*sell, 97*p*sell)
            return gross - 100*fee*unit > 85*debit(p)

        need95 = _first(recovery_ok)
        required = _first(lambda b: recovery_ok(b) and opening_ok(b)) if possible else None
        if not possible:
            assert not opening_ok(max(p, need95))

        def at_minimum(left, right):
            if required is None:
                return None
            gross = required * sell
            def covers(n):
                cost = debit(p, deposit, left*n)
                paid = (2*fee + (left+right)*n)*unit
                net = min(gross, D(".97")*p*sell) - (fee + right*n)*unit
                return cost <= 800_000 and gross-paid >= D(".95")*p*buy and net > D(".85")*cost
            result = _last(covers)
            assert result >= 0 and covers(result) and not covers(result + 1)
            return result

        locked = _first(lambda b: b*sell - fee*unit >= debit(p))
        released = _first(lambda b: b*sell - fee*unit + deposit*unit >= debit(p))
        return dict(principal=p, deposit=deposit, strict_min=strict, minimum=minimum, maximum=maximum,
                    entry=entry, sale=sale, both=both, required=required, need95=need95,
                    recover_locked=locked, recover_released=released,
                    at_min_entry=at_minimum(1, 0), at_min_sale=at_minimum(0, 1),
                    at_min_both=at_minimum(1, 1))


def _audit(rows, sol, usdc, rents):
    checked = {}
    fields = 0
    for r in rows:
        key = r["tier_bps"], r["size"], r["bridge"]
        assert key not in checked, ("duplicate", key)
        calculated = _case(key, sol, usdc, rents)
        for field, value in calculated.items():
            assert type(r[field]) is type(value) and value == r[field], (key, field, value, r[field])
            fields += 1
        checked[key] = calculated
    assert checked.keys() == set(CASES), "missing comparison"
    for tier, size in product((500, 750, 1000), (165, 170)):
        no_bridge, existing, new = (checked[tier, size, state] for state in ("absent", "present", "new"))
        assert no_bridge == existing
        assert no_bridge["principal"] == new["principal"]
        assert no_bridge["recover_released"] == new["recover_released"]
        assert new["deposit"] - no_bridge["deposit"] == rents[165]
    return {"cases": len(checked), "fields": fields, "paired_controls": 6}


def check(lab, rows):
    base = lab / "progress50" / "steps" / "size"
    rates = json.loads((base / "Prices.json").read_bytes(), parse_float=D)
    records = json.loads((base / "Rents.json").read_bytes())["records"]
    assert len(records) == 2 and {x["size"] for x in records} == {165, 170}
    rents = {x["size"]: _positive_integer(x["lamports"]) for x in records}
    return _audit(rows, D(rates["sol"]["price"]), D(rates["usdc"]["price"]), rents)


def tests():
    """Constructed witnesses only. Includes signed strict limits and withheld inputs."""
    rents = {165: 750_000, 170: 770_000}
    key = (500, 165, "absent")
    args = (D(50), D(1), rents)
    base = _case(key, *args)
    assert base == dict(principal=400_000, deposit=750_000, strict_min=304_167, minimum=400_000,
                        maximum=760_000, entry=270_588, sale=229_999, both=124_324,
                        need95=385_000, required=385_000, recover_locked=442_500, recover_released=405_000,
                        at_min_entry=0, at_min_sale=0, at_min_both=0)
    assert _case((500, 165, "present"), *args) == base
    blocked = _case((500, 165, "new"), *args)
    assert blocked["required"] is None and blocked["strict_min"] == 569_792
    assert blocked["entry"] == -479_412 and blocked["sale"] == -407_501
    # 407500 fewer lamports on sale buys only equality, still a refusal.
    assert D(388_000) - (50_000 - 407_500)*D(".05") == D(".85")*477_500
    high = _case((1000, 165, "new"), *args)
    old = _case((1000, 165, "present"), *args)
    assert high["principal"] == old["principal"] == 722_500
    assert high["entry"] == high["both"] == 0 and high["sale"] > 0
    assert old["maximum"] == 760_000 > old["principal"]
    assert _case(key, D(50), D(".999"), rents)["principal"] == 400_401
    assert _case((750, 165, "present"), D(50), D(".999"), rents)["principal"] == 600_600
    assert _case(key, D(50), D("1.001"), rents)["principal"] == 400_000
    extra = ("at_min_entry", "at_min_sale", "at_min_both")
    assert all(blocked[k] is None for k in extra)
    # 0.99 microdollars of spare recovery, priced at 0.0500001 per lamport.
    recovery_bound = _case(key, D("50.0001"), D(1), rents)
    assert recovery_bound["required"] == 385_001 and tuple(recovery_bound[k] for k in extra) == (19, 19, 9)
    # One microdollar above strict opening equality, with 95% not binding.
    mark_bound = _case(key, D(50), D(1), {165: 1_000_000})
    assert mark_bound["required"] == 387_126 and tuple(mark_bound[k] for k in extra) == (23, 19, 10)
    holds = [(key, D(80), D(1), rents), (key, D(50), D(".994"), rents),
             (key, D("NaN"), D(1), rents), (key, D(50), D(1), {}),
             (key, D(50), D(1), {165: True}), ((500, 165, "unknown"), *args)]
    for request in holds:
        try:
            _case(*request)
        except ValueError:
            continue
        raise AssertionError("unresolved case admitted")
    rows = [dict(tier_bps=t, size=s, bridge=b, **_case((t, s, b), *args)) for t, s, b in CASES]
    assert _audit(rows, *args) == dict(cases=18, fields=270, paired_controls=6)
    bad = [rows[1:], [rows[0], *rows]]
    for field, value in base.items():
        bad.append([rows[0] | {field: value + 1}, *rows[1:]])
    for altered in bad:
        try:
            _audit(altered, *args)
        except AssertionError:
            continue
        raise AssertionError("altered calculation accepted")
    return 15 + len(holds) + len(bad)
