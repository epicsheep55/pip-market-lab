"""Synthetic selection and queue transitions using the shared public proof reader.

No provider, account or clock reads. The 2 ms callback delay is a test input.
The earlier parity helper supplies only pinned pure dispatch and token gates.
"""
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace as NS

HERE = Path(__file__).resolve().parent
BASELINE = HERE.parent / "critic/selector_v3.txt"
PROPOSED = HERE.parent / "select_preview.py"
P = run_path(str(HERE / "parity.py"))
OLD, NEW = P["projections"]()
PROOF = run_path(str(HERE.parents[1] / "opportunity/lead/reference_rate.py"))
require = P["require"]
NANO = 1_000_000_000
TICK = 100*NANO
WALL = 1000
SLOW = ("price_age", "mint_age", "observed_age", "migration_age",
        "disarm_during_rate", "execution_during_priced", "stale_during_priced")
MUTATIONS = {
    "execution": {"execution": "paper"}, "stops": {"protective_stops_active": True},
    "entered": {"positions": ["synthetic"]}, "stale": {"stale": ["synthetic"]},
    "reference": {"reference_only": False}, "armed": {"armed": True},
    "connected": {"connected": True}, "authorization": {"authorized": True},
    "pending": {"pending": True}, "halted": {"halt_until": 1},
    "strategy": {"entry_strategy": "market"}, "unknown": {"execution": None},
    "active": P["ACTIVE"],
}


def observe(choose, phase, case):
    """The first selection has no wait. A queued guard sees 100 ms more elapsed."""
    state = NS(phase="initial", ns=0, changed=False, armed=False, reads=0)
    book = deepcopy(P["BASE"])
    token = NS(**P["TOKEN"])
    queue = phase == "queued"
    advance = 100_000_000 if queue else 0
    # Before the deliberately slow callback, the relevant input has 1 ms left.
    old = 0.101 if queue else 0.001
    if case == "observed_age":
        token.observed_at = WALL - 90 + old
    if case == "migration_age":
        token.migration_at = WALL - 90 + old

    def stamp(original_age):
        return PROOF["Stamp"](WALL, TICK, 0, original_age)

    proof = PROOF["capture"](
        token, cycle=7, slot=1000, block=1000, raw_usdc=Decimal("1.0"),
        price_clock=stamp(60-old if case == "price_age" else 0),
        mint_clock=stamp(30-old if case == "mint_age" else 0))
    require(proof is not None, "Failed to establish synthetic public rate")

    def clock():
        return WALL + state.ns/NANO, TICK + state.ns

    def rate(*args, **kwargs):
        state.reads += 1
        value = PROOF["reference_usdc"](*args, **kwargs)
        if state.phase == phase and not state.changed:
            if case.endswith("_age"):
                state.ns += 2_000_000
                state.changed = True
            if case == "disarm_during_rate":
                state.armed = True
                state.changed = True
        return value

    def priced(*args):
        result = OLD.__globals__["priced"](*args)
        if state.phase == phase and not state.changed and case.endswith("_during_priced"):
            book.update(MUTATIONS[case.split("_")[0]])
            state.changed = True
        return result

    def mutate():
        if case in MUTATIONS:
            book.update(deepcopy(MUTATIONS[case]))
        if case == "empty_book":
            book.clear()
        if case == "missing_stale":
            book.pop("stale")
        if case == "missing_positions":
            book.pop("positions")
        if case == "disarm_lost":
            state.armed = True

    if not queue:
        mutate()
    options = choose(book, token, .75, mode="live", watching=True,
                     disarmed=lambda: not state.armed, cycle=7, proof=proof, clock=clock,
                     reference_usdc=rate, eligible=OLD.__globals__["eligible"], priced=priced)
    if queue:
        require(options is not None, f"Initial selection failed before mutation: {case}")
        state.phase, state.ns, state.reads = phase, advance, 0
        mutate()
        accepted = options["reference_guard"](token, options["usdc"]) is True
    else:
        accepted = options is not None
    if case in SLOW:
        require(state.changed, f"Counterexample did not execute: {phase} {case}")
    if case in ("price_age", "mint_age"):
        now, tick = clock()
        require(PROOF["reference_usdc"](token, proof, cycle=7, now=now, tick_ns=tick) is None,
                "Public evidence has not expired")
    if options is not None:
        require(options["usdc"] == 1.0 and options["preview"] is True, "Wrong rate or route")
    return accepted, state.reads


def unchanged_active(choose):
    """No reference observations on active ordinary, narrow or preview paths."""
    tested = 0
    touched = []
    for asset in ("WSOL", "USDC"):
        for fee, marker in ((False, "verified"), (False, "unknown"), (True, "unknown")):
            for strategy in ("market", "original"):
                book = P["ACTIVE"] | {"entry_strategy": strategy}
                token = dict(quote_mint=asset, fee_room=fee, mint_check=marker)
                def track(*args, **kwargs):
                    for flag in ("disarmed", "reference_usdc", "clock"):
                        kwargs[flag] = lambda *a, **kw: touched.append("reference")
                    return choose(*args, **kwargs)
                before = P["run"](OLD, book, track, token=token)
                after = P["run"](NEW, book, track, token=token)
                require(before == after and not touched, "Changed active dispatch")
                tested += 1
    return tested


def assess(path):
    choose = run_path(str(path))["reference_options"]
    result = dict(active_parity=unchanged_active(choose))
    for phase in ("initial", "queued"):
        unsafe = []
        blocked = []
        for case in (*MUTATIONS, "empty_book", "missing_stale", "missing_positions", "disarm_lost"):
            allowed, reads = observe(choose, phase, case)
            require(not allowed, f"{phase} failed to block {case}")
            require(phase != "initial" or not reads, "Ineligible initial proof read")
            blocked.append(case)
        require(observe(choose, phase, "steady")[0], "Unchanged scope should pass")
        for case in SLOW:
            if observe(choose, phase, case)[0]:
                unsafe.append(case)
        result[phase] = dict(blocked=len(blocked), unchanged=1, callback_cases=len(SLOW),
                             incorrect_acceptances=unsafe)
    return result


def baseline():
    require(sha256(BASELINE.read_bytes()).hexdigest() ==
            "f3fd968edf2b8e2c1aab34a3ef271bf7b22828e16fcdcaf38046a2b26315891d", "V3 changed")
    result = assess(BASELINE)
    for phase in ("initial", "queued"):
        require(result[phase]["incorrect_acceptances"] == list(SLOW), "V3 witness changed")
    return result


def check():
    result = assess(PROPOSED)
    for phase in ("initial", "queued"):
        require(not result[phase]["incorrect_acceptances"], str(result[phase]))
    return result
