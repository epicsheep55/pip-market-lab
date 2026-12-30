"""Independent fictional challenges for the PIP-425 prefix boundary."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path


ROOT = Path(__file__).resolve().parents[1]
example = run_path(str(ROOT / "fiction.py"))["example"]
state = run_path(str(ROOT / "state.py"))
seal, replay = state["example_events"], state["replay"]


def check(case, events, cap, exact=False):
    before = deepcopy((case, events))
    result = replay(case, events)
    if (case, events) != before:
        raise AssertionError("Input rewritten during replay")
    if (type(result.get("official")) is not int or result["official"] != 1
            or type(result.get("verified_trades")) is not int or result["verified_trades"] != 0
            or type(result.get("official_credit")) is not int or result["official_credit"] != 0
            or result.get("trusted") is not False or result.get("mode") != "fictional"
            or result.get("live_authority") is not False or not result.get("reason")):
        raise AssertionError("Fiction gained authority, credit or an unexplained state")
    level = result.get("hypothetical")
    if type(level) is not int or not 1 <= level <= cap or (exact and level != cap):
        raise AssertionError(f"Expected {'exactly' if exact else 'at most'} {cap}, got {result!r}")
    return level


def alternative(which):
    case = example()
    cost = case["costs"]
    if which == "history":
        case["market"]["rows"][0]["scan"] += 1
    elif which == "lot":
        for component in (case["pair"], cost):
            component["buy"]["minimum"] += 1
            component["sale"]["units_in"] += 1
    elif which == "cost":
        cost["entry"]["network"] += 1
        cost["debit"] += 1
        cost["net_recovery"] -= 1
    else:
        raise ValueError("Unknown fictional alternative")
    return case


def splice_checks():
    base = example()
    original = seal(base)
    if len(original) != 3:
        raise AssertionError("Expected a three-stage fictional path")
    for n in range(4):
        check(base, original[:n], n + 1, exact=True)
    probes = 0
    for i, name in enumerate(("history", "lot", "cost")):
        other = alternative(name)
        events = seal(other)
        check(other, events, 4, exact=True)
        # Reject reuse even when later components happen to be byte-identical.
        for j in range(i, 3):
            for case, own, foreign in ((base, original, events), (other, events, original)):
                mix = deepcopy(own)
                mix[j] = deepcopy(foreign[j])
                try:
                    check(case, mix, j + 1)
                except AssertionError as exc:
                    raise AssertionError(f"Reused stage {j+2} across {name} variants: {exc}") from exc
                probes += 1
    return probes


def corruptions():
    for path, value, cap in (
        ("mode", "retained", 1), ("mode", "real", 1), ("mode", True, 1),
        ("mode", "fictional ", 1), ("official", 4, 1), ("live_authority", True, 1),
        ("market", [], 1), ("pair", [], 2), ("costs", [], 3),
        ("market.selected", True, 1), ("market.original_order", False, 1),
        ("market.rows.1.verified", 1, 1), ("market.rows.1.migration", None, 1),
        ("market.rows.1.market", 1001, 1), ("market.rows.1.veto", True, 1),
        ("market.rows.1.trusted", True, 1), ("review", 1001, 1),
        ("pair.scan_i", 0, 2), ("pair.profile", "watch75", 2),
        ("pair.buy.units_in", 500001, 2), ("pair.buy.minimum", 994, 2),
        ("pair.sale.units_in", 992, 2), ("pair.sale.pool", 3, 2),
        ("pair.sale.asset", 2, 2), ("pair.buy.expiry", 999, 2),
        ("pair.sale.received", 1001, 2), ("pair.buy.request", 939, 2),
        ("pair.sale.request", 953, 2), ("pair.buy.trusted", True, 2),
        ("costs.buy.units_in", 499999, 3), ("costs.sale.units_in", 992, 3),
        ("costs.principal", 500001, 3), ("costs.refund_assumed", 1000, 3),
        ("costs.debit", 501599, 3), ("costs.net_recovery", 485175, 3),
        ("costs.exit.other", None, 3), ("costs.entry.reviewed", True, 3),
    ):
        case = example()
        obj = case
        *prefix, field = path.split(".")
        for key in prefix:
            obj = obj[int(key) if key.isdigit() else key]
        obj[field] = value
        yield path, case, cap
    for earlier in (910, 900):
        case = example()
        case["market"]["rows"][0].update(macro_yes=True, veto=False,
                                         market=earlier, migration=earlier)
        yield f"substituted later scan after {earlier}", case, 1
    for name in ("asset", "pool", "units_in"):
        case = example()
        for record in (case["pair"], case["costs"]):
            record["sale"][name] += 1
        yield f"copied sale mismatch {name}", case, 2
    case = example()
    for record in (case["pair"], case["costs"]):
        for side in ("buy", "sale"):
            record[side].update(asset=3, pool=4)
    yield "both quotes and receipts on another market", case, 2
    case = example()
    for record in (case["pair"], case["costs"]):
        record["buy"]["units_in"] = 750000
    case["costs"].update(principal=750000, debit=751600)
    yield "coherent purchase at a different size", case, 2
    case = example()
    case["costs"]["entry"]["network"] += 1
    case["costs"]["debit"] += 1
    yield "entry recomputed with stale net recovery", case, 3
    case = example()
    for record in (case["pair"], case["costs"]):
        record["sale"]["minimum"] = 476199
    case["costs"]["net_recovery"] = 474999
    yield "coherent result one unit below recovery floor", case, 3


def rejection_checks():
    original = seal(example())
    tested = 0
    for name, case, cap in corruptions():
        for reseal in (False, True):
            try:
                check(case, seal(case) if reseal else original, cap)
            except ValueError:
                pass
            except AssertionError as exc:
                raise AssertionError(f"{name} with reseal={reseal}: {exc}") from exc
            tested += 1
    return tested


def missing_checks():
    for i, key in enumerate(("market", "pair", "costs")):
        case = example()
        events = seal(case)
        del case[key]
        check(case, events, i+1, exact=True)
    return 3


def proof():
    return dict(result=dict(splices=splice_checks(), invalid_inputs=rejection_checks(),
                            missing_components=missing_checks(), fictional_positive_paths=4,
                            official=1, verified_trades=0, live_authority=False), issues=[])
