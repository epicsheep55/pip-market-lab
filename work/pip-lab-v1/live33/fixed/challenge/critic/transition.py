"""Synthetic session changes between reference selection and hypothetical dispatch.

No reader, wallet, runtime or application import. The positive rate is built
with Opportunity's offline proof helper. The live view is an ordinary dict.
"""

from copy import deepcopy
from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import runpy
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
INITIAL = "f3fd968edf2b8e2c1aab34a3ef271bf7b22828e16fcdcaf38046a2b26315891d"
SUPPLIER = "f472b47eb278954e3d4c6703f0f8c15314d8ae2a16eb05c582f7dc852559e2e0"
FOURTH = "207346d74c055f5f9a91cba85fbd2e4891b4d8200905d387ccc3976366472c8f"
REVISED = "be9b08682398f9384b8e23516e9bde22ca39cb85bab9dff3004bcaa877e3cc0e"
CURRENT = "5971191a017c54daf2e687e613dd99cd930a80f465fce3e1ca85bb72aae3567d"
LATEST_RATE = "37c09ff4f18595e576ad2f1419bc95fb6af028cb4388d853d9a9ceeda8697db4"
NOW = 1_700_000_000
TICK = 50_000_000_000
CYCLE = 4
ABSENT = object()


def view():
    return dict(mode="live", execution="real", protective_stops_active=False,
                reference_only=True, connected=False, armed=False, authorized=False,
                pending=False, funded=True, positions=[], stale=[], halt_until=0,
                usdc_price=.999)


def context():
    return dict(mode="live", watching=True, cycle=CYCLE, disarmed=True,
                stopped=False, book=view(), now=NOW, tick_ns=TICK)


def scope(state):
    """An independent positive witness for the callback contract, not an app patch."""
    b = state.get("book")
    return (state.get("mode") == "live" and state.get("watching") is True
            and type(state.get("cycle")) is int and state["cycle"] == CYCLE
            and state.get("disarmed") is True and state.get("stopped") is False
            and type(b) is dict and b.get("mode") == "live" and b.get("execution") == "real"
            and b.get("reference_only") is True and "entry_strategy" not in b
            and type(b.get("funded")) is bool
            and all(b.get(k) is False for k in (
                "armed", "authorized", "connected", "pending", "protective_stops_active"))
            and all(type(b.get(k)) is list and len(b[k]) == 0 for k in ("stale", "positions"))
            and type(b.get("halt_until")) in (int, float) and b["halt_until"] == 0)


def changes():
    for key, values in {
        "connected": (True, 0, None, ABSENT), "armed": (True, 0, ABSENT),
        "authorized": (True, 0, ABSENT), "pending": (True, 0, None, ABSENT),
        "funded": (1, None, ABSENT), "protective_stops_active": (True, 0, ABSENT),
        "positions": (["occupied"], None, ABSENT), "stale": (["expired"], False, ABSENT),
        "reference_only": (False, 1, ABSENT), "entry_strategy": ("market", None),
        "execution": ("paper", ABSENT), "mode": ("mock", ABSENT),
        "halt_until": (False, 100, ABSENT),
    }.items():
        for i, value in enumerate(values):
            b = view()
            if value is ABSENT:
                b.pop(key)
            else:
                b[key] = value
            yield f"book/{key}/{i}", {"book": b}
    for key, values in {
        "cycle": (CYCLE + 1, float(CYCLE), None),
        "watching": (False, 1, None), "mode": ("mock", None),
        "stopped": (True, 0, None), "book": (None, {}, False),
    }.items():
        for i, value in enumerate(values):
            yield f"scope/{key}/{i}", {key: value}


def implementation(path, expected):
    assert sha256(path.read_bytes()).hexdigest() == expected
    return runpy.run_path(str(path))


def test_selector(selector, provider, *, review=False):
    token = SimpleNamespace(source="live", dex_id="pumpswap", quote_mint="USDC",
        token_program="SPL", mint_check="verified", migration_verified=True,
        contract_safe=True, migration_source="Solana finalized · PumpSwap",
        mint="sample", pair="pool", migration_at=NOW - 10, observed_at=NOW - 10,
        price=.05, mint_decimals=6)
    stamp = provider["Stamp"](NOW, TICK, 0, 0)
    proof = provider["capture"](token, cycle=CYCLE, slot=1000, block=1000, raw_usdc=Decimal("1"),
                                 price_clock=stamp, mint_clock=stamp)
    assert proof is not None

    def select(state, callback, **patch):
        options = dict(mode="live", watching=True, cycle=CYCLE, disarmed=callback, proof=proof,
                       clock=lambda: (state["now"], state["tick_ns"]),
                       reference_usdc=provider["reference_usdc"],
                       eligible=lambda *_: True, priced=lambda *_: True)
        return selector(state["book"], token, .75, **(options | patch))

    def guard(state, callback, **patch):
        opts = select(state, callback, **patch)
        assert opts and opts["preview"] is True and opts["usdc"] == 1.
        fn = opts["reference_guard"]
        assert fn(token, 1.) is True
        return lambda: fn(token, 1.)

    # One callback reads the disarm flag alone. The other checks the complete
    # CURRENT view. Replace the view rather than mutating a cached reference.
    weak, strict, equality, mutable, total = [], [], [], 0, 0
    for label, patch in changes():
        total += 1
        state = context()
        cached = deepcopy(state)
        flag_only = guard(state, lambda: state.get("disarmed"))
        exact = guard(state, lambda: scope(state))
        equal = guard(state, lambda: state == cached)
        state.update(deepcopy(patch))
        assert not scope(state)
        if flag_only():
            weak.append(label)
        if exact():
            strict.append(label)
        if equal():
            equality.append(label)
        if label.startswith("book/"):
            # A mutation of the same dict is separately caught by preview_rate.
            same = context()
            checked = guard(same, lambda: True)
            same["book"].clear()
            same["book"].update(patch["book"])
            assert checked() is False, label
            mutable += 1
    assert not strict and weak and equality
    assert "scope/cycle/0" in weak and "book/pending/0" in weak
    assert "book/pending/1" in equality and "scope/cycle/1" in equality

    def raising():
        raise OSError("synthetic unavailable")

    state = context()
    failures = (None, False, True, lambda: False, lambda: None, lambda: 1, lambda: "true", raising)
    for callback in failures:
        assert select(state, callback) is None
        current = [lambda: True]
        chosen = guard(state, lambda: current[0]())
        current[0] = callback
        assert chosen() is False
    for wrong in (0, CYCLE + 1, None, float(CYCLE), True, 2**53):
        assert select(state, lambda: True, cycle=wrong) is None
    assert select(state, lambda: True, proof=None) is None

    # Supply a stale clock value deliberately, alongside the honest advancing
    # clock, to distinguish proof freshness from the duty to sample again.
    honest = guard(state, lambda: scope(state))
    frozen = guard(state, lambda: scope(state), clock=lambda: (NOW, TICK))
    state["tick_ns"] = TICK + 30_000_000_000
    assert honest() is True
    state["tick_ns"] += 1
    assert honest() is False and frozen() is True

    # A cycle change inside an ordinary check must veto the current decision.
    during = []
    for key in ("eligible", "priced"):
        state = context()
        enabled = False

        def switch(*_):
            if enabled:
                state["cycle"] += 1
            return True

        dispatch = guard(state, lambda: scope(state), **{key: switch})
        enabled = True
        if dispatch():
            during.append(key)
        assert state["cycle"] == CYCLE + 1
    assert during == ([] if review else ["eligible", "priced"])

    state = context()
    observation = list(proof.observation)
    assert type(observation[6]) is int and observation[6] == 6
    observation[6] = 6.0
    forged = replace(proof, observation=tuple(observation))
    assert forged == proof
    forged_held = select(state, lambda: scope(state), proof=forged) is None
    assert forged_held is review
    registration = review_checks(select, token, failures) if review else None
    return dict(replacement_cases=total, flag_only_admitted=len(weak),
                typed_scope_admitted=len(strict), loose_equality_admitted=len(equality),
                equality_traps=equality, cached_dictionary_mutations_rejected=mutable,
                missing_false_or_throwing_callbacks_rejected=2 * len(failures),
                incorrect_cycles_rejected=6, missing_proof_rejected=True,
                frozen_clock_hides_expiry=True, advancing_clock_detects_expiry=True,
                cycle_switch_during_checks_admitted=during, wrong_type_proof_held=forged_held,
                registration=registration,
                requests=0, fresh_sales=0)


def review_checks(select, token, failures):
    candidate = SimpleNamespace(**vars(token), entry_quote_raw=750000, quote_usdc_price=1.)
    recorded = []
    state = context()
    for callback in failures:
        assert select(state, callback, on_selected=recorded.append) is None
    for patch in ({"proof": None}, {"cycle": CYCLE + 1}, {"eligible": lambda *_: False},
                  {"priced": lambda *_: False}, {"clock": lambda: (NOW, TICK + 30_000_000_001)}):
        assert select(state, lambda: scope(state), on_selected=recorded.append, **patch) is None
    assert not recorded

    rejected = 0
    for label, patch in changes():
        state = context()
        recorded = []
        opts = select(state, lambda: scope(state), on_selected=recorded.append)
        assert opts and len(recorded) == 1
        check, = recorded
        assert check(candidate, NOW, TICK) is True
        state.update(deepcopy(patch))
        assert opts["reference_guard"](token, 1.) is False, label
        assert check(candidate, NOW, TICK) is False, label
        assert recorded == [check]
        rejected += 1

    state = context()
    recorded = []
    opts = select(state, lambda: scope(state), on_selected=recorded.append)
    check, = recorded
    for patch in ({"entry_quote_raw": 750000.}, {"entry_quote_raw": 750001},
                  {"quote_usdc_price": True}, {"quote_usdc_price": .999},
                  {"mint": "different"}, {"pair": "different"}, {"migration_at": NOW - 11}):
        assert check(SimpleNamespace(**(vars(candidate) | patch)), NOW, TICK) is False
    assert check(candidate, NOW, TICK) is True
    state["tick_ns"] += 30_000_000_001
    assert check(candidate, NOW, TICK) is False

    # Deliberately adversarial registrars, unlike a normal local list append.
    # A registration does not by itself authorize a dispatch or review.
    state = context()
    recorded = []
    def move_cycle(fn):
        recorded.append(fn)
        state["cycle"] += 1

    opts = select(state, lambda: scope(state), on_selected=move_cycle)
    assert opts and opts["reference_guard"](token, 1.) is False
    check, = recorded
    assert check(candidate, NOW, TICK) is False

    state = context()
    recorded = []
    def broken_registration(fn):
        recorded.append(fn)
        raise OSError("registration interrupted")

    try:
        select(state, lambda: scope(state), on_selected=broken_registration)
    except OSError:
        pass
    else:
        raise AssertionError("registration error no longer propagated")
    check, = recorded
    assert check(candidate, NOW, TICK) is True
    return dict(invalid_selections_without_registration=len(failures) + 5,
                typed_dispatch_and_review_rejections=rejected,
                invalid_copies_rejected=7, delayed_review_rejected=True,
                registration_cycle_change_returns_options_but_both_guards_reject=True,
                partial_registration_error_propagated=True,
                retained_guard_after_partial_registration_still_callable=True)


def verify():
    use = implementation(HERE / "wrapper_initial.txt", INITIAL)
    proof = implementation(HERE / "rate_initial.txt", SUPPLIER)
    revised = implementation(HERE / "wrapper_v4.txt", FOURTH)
    supplier = implementation(HERE / "rate_v4.txt", REVISED)
    current = implementation(HERE / "wrapper_current.txt", CURRENT)
    latest = implementation(HERE / "rate_current.txt", LATEST_RATE)
    return dict(initial=test_selector(use["reference_options"], proof),
                fourth=test_selector(revised["reference_options"], supplier, review=True),
                current=test_selector(current["reference_options"], latest, review=True))


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
