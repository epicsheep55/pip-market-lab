"""One difference per trial unless the case explicitly changes both sides of a binding."""
from copy import deepcopy
from dataclasses import replace
from decimal import Decimal


def profiles(k):
    p = k["profile"]
    for key, value in (("study", "ordinary"), ("mode", "inactive"), ("risk_mode", "fixed"),
                       ("roster", "other"), ("capital_exact", "7.9999999999999999999"),
                       ("cash_micro_usd", 8000001), ("equity_micro_usd", 7999999),
                       ("positions", False), ("pending", True), ("armed", True),
                       ("connected", True), ("authorized", True), ("approved", True)):
        yield key, dict(profile=p | {key: value})
    yield "missing", dict(profile=None)
    yield "no_study", dict(profile={key: value for key, value in p.items() if key != "study"})
    for field, value in (("amount", .399999), ("amount", .400001), ("amount", .5),
                         ("amount", Decimal(".4")), ("amount", True), ("gas_usd", 0),
                         ("slippage_pct", 0), ("fee_pct", 0)):
        yield "plan_" + field + "_" + str(value), dict(plan=replace(k["plan"], **{field: value}))


def bindings(k):
    proof = k["proof"]
    for label, cycle in (("miss", None), ("bool", True), ("float", float(k["cycle"])),
                         ("different", k["cycle"] + 1)):
        yield label, dict(cycle=cycle)
    yield "proof_missing", dict(proof=None)
    yield "cycle_disagrees", dict(proof=replace(proof, cycle=k["cycle"] + 1))
    yield "cycle_relabel", dict(cycle=k["cycle"] + 1, proof=replace(proof, cycle=k["cycle"] + 1))
    yield "slot_relabel", dict(proof=replace(proof, slot=proof.slot + 1, block=proof.block + 1))
    yield "bad_slot", dict(proof=replace(proof, block=proof.slot + 97))
    yield "fake_rate", dict(proof=replace(proof, raw_usdc=Decimal("1.0001")))
    yield "scalar_rate", dict(proof=replace(proof, raw_usdc=1.))
    yield "dust_rate", dict(proof=replace(proof, raw_usdc=Decimal("1.00000000000000000001")))
    yield "wrong_observation", dict(proof=replace(proof, observation=proof.observation[:-1]))
    for key, age in (("mint_clock", 30), ("price_clock", 60)):
        stamp = getattr(proof, key)
        for field, value in (("age", age+1), ("date_age", age+1), ("age", False),
                              ("tick_ns", -1), ("wall", float("nan"))):
            changed = replace(proof, **{key: replace(stamp, **{field: value})})
            yield f"{key}_{field}_{value}", dict(proof=changed)
    for key, value in (("contract_safe", False), ("mint_check", "unchecked"),
                       ("mint_decimals", 6.0), ("price", True), ("migration_verified", 1),
                       ("migration_pool", "other"), ("migration_source", "other"),
                       ("observed_at", 0), ("migration_at", 0), ("audit_at", 0),
                       ("sale_at", None), ("liquidity_usd", 100000.), ("source", "mock"),
                       ("pair", "other"), ("quote_full", True)):
        if type(getattr(k["candidate"], key)) is type(value) and getattr(k["candidate"], key) == value:
            continue
        yield "candidate_" + key, dict(candidate=replace(k["candidate"], **{key: value}))


def bodies(k):
    yield "point_mismatch", dict(point="wrong")
    yield "swap", dict(entry=k["reverse"], reverse=k["entry"])
    yield "duplicate_entry", dict(reverse=k["entry"])
    for side in ("entry", "reverse"):
        base = k[side]
        for label, changed in (("none", None), ("empty", {}), ("not_dict", [base])):
            yield f"{side}_{label}", {side: changed}
        for key in ("inAmount", "outAmount", "otherAmountThreshold", "priceImpactPct",
                    "routePlan", "slippageBps", "swapInstruction"):
            yield f"{side}_omit_{key}", {side: {key2: value for key2, value in base.items() if key2 != key}}
        for key, value in (("otherAmountThreshold", str(int(base["otherAmountThreshold"]) - 1)),
                           ("otherAmountThreshold", str(int(base["otherAmountThreshold"]) + 1)),
                           ("inAmount", "0" + base["inAmount"]), ("inAmount", int(base["inAmount"])),
                           ("inAmount", str(int(base["inAmount"]) + 1)),
                           ("outAmount", "0"), ("outAmount", str(2**64)),
                           ("slippageBps", 74), ("slippageBps", 75.), ("transactionVersion", False),
                           ("priceImpactPct", "0.010000000000000001"), ("priceImpact", 0.1),
                           ("transaction", "extra"), ("unknown", True), ("routePlan", []),
                           ("routePlan", base["routePlan"] * 2), ("swapMode", "ExactOut")):
            yield f"{side}_{key}_{str(value)[:4]}", {side: base | {key: value}}
        for inner in ("step", "swap"):
            mutations = [("bps", 9999), ("bps", 10000.), ("unknown", 0)] if inner == "step" else [
                ("ammKey", "other"), ("label", "other"), ("inputMint", base["outputMint"]),
                ("inAmount", str(int(base["inAmount"]) + 1)), ("outAmount", "1"), ("unknown", 0)]
            for key, value in mutations:
                changed = deepcopy(base)
                step = changed["routePlan"][0]
                (step if inner == "step" else step["swapInfo"])[key] = value
                yield f"{side}_{inner}_{key}_{type(value).__name__}", {side: changed}
    # These outer values still imply exactly the original 397000 lot.
    changed = deepcopy(k["entry"])
    changed["outAmount"] = changed["routePlan"][0]["swapInfo"]["outAmount"] = "399999"
    yield "same_lot_outer_only", dict(entry=changed)
    for raw in (396999, 397001, 400000):
        changed = deepcopy(k["reverse"])
        changed["inAmount"] = changed["routePlan"][0]["swapInfo"]["inAmount"] = str(raw)
        yield f"reverse_lot_{raw}", dict(reverse=changed)


def clocks(k):
    times = k["clocks"]
    yield "missing", dict(clocks=None)
    yield "truncated", dict(clocks=times[:-1])
    yield "extra", dict(clocks=times + times[-1:])
    for index, (wall, tick) in enumerate(times):
        for name, stamp in (("tick_bool", (wall, True)), ("bad_wall", (float("nan"), tick)),
                            ("tick_float", (wall, float(tick)))):
            yield f"{name}_{index}", dict(clocks=times[:index]+(stamp,)+times[index+1:])
        if index > 0:
            old_wall, old_tick = times[index-1]
            for name, stamp in (("back_wall", (old_wall-1, tick)), ("back_tick", (wall, old_tick-1))):
                yield f"{name}_{index}", dict(clocks=times[:index]+(stamp,)+times[index+1:])
    for axis in (0, 1):
        changed = [list(row) for row in times]
        changed[3][axis] = changed[1][axis] + (2.099999 if not axis else 2099999999)
        yield f"early_reverse_{axis}", dict(clocks=tuple(map(tuple, changed)))
        changed = [list(row) for row in times]
        changed[-1][axis] += (61 if not axis else 61000000000)
        yield f"review_expired_{axis}", dict(clocks=tuple(map(tuple, changed)))
