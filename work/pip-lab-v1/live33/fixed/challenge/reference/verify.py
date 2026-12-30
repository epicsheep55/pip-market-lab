"""Direct candidate preflight only, independent of the proof wrapper.

Every candidate is artificial. The exact public scanner mark is represented
by a supplied scalar or None, with an unrelated historical book mark of 1.
The canonical-address helper is replaced with one designated synthetic pair.
"""
import hashlib
import json
from pathlib import Path
import runpy


HERE = Path(__file__).resolve().parent
ROUTING = HERE.parents[1] / "routing"
FACTS = "95f1147c69030962471e1a724b1d3b271838db5dfeb64af80978d3412bba2850"
V2 = "0a7fb0a6c379c69695f6699af676cfe3776f02b764fd7cbe177d48e1858fab31"
V3 = "481c8ddec849aa9d7fb679fee06b4e734d4a18b28d9aeba4f40b348cccc7b882"


def verify():
    path = HERE / "facts.py"
    if path.resolve() != path or hashlib.sha256(path.read_bytes()).hexdigest() != FACTS:
        raise ValueError("changed source predicates")
    ref = runpy.run_path(str(path))
    check = ref["check"]
    env = ref["primitives"]()
    old = ref["selector"](ROUTING / "second" / "select_preview.py", V2)
    new = ref["selector"](HERE / "selection3.txt", V3)
    now, rate = ref["NOW"], ref["RATE"]

    def selected(token, *, method=new, **kwargs):
        return ref["proposal"](method, env, token, **kwargs)

    def token(**changes):
        c = ref["candidate"]()
        vars(c).update(changes)
        return c

    failed_old = []
    for label, value in (("bool", True), ("list", ["untrusted"]), ("whitespace", " "), ("unknown", "unknown")):
        c = token(migration_source=value)
        check(selected(c, method=old) == rate and selected(c) is None, label)
        failed_old.append(label)

    allowed = {
        "verified_zero_decimals": {},
        "eighteen_decimals": {"mint_decimals": 18},
        "exactly_90_seconds": {"observed_at": now - 90, "migration_at": now - 90},
        "restricted": {"token_program": "restricted", "mint_check": "verified · restricted routes"},
        "wrapped_quote": {"quote_mint": "WSOL"},
    }
    for name, changes in allowed.items():
        check(selected(token(**changes)) == rate, name)
    refusals = {
        "source": ["mock", None],
        "dex_id": ["raydium", None],
        "contract_safe": [False, 1, None],
        "migration_verified": [False, 1, None],
        "migration_source": ["", None],
        "migration_pool": ["different"],
        "migration_mint": ["different"],
        "pair": ["other_pool"],
        "mint": ["other_coin"],
        "quote_mint": ["other"],
        "mint_decimals": [None, False, 0., -1, 19, "0"],
        "mint_check": ["unverified", "verified · restricted routes"],
        "token_program": ["unknown", "restricted"],
        "price": [True, None, 0, -1, float("nan"), float("inf"), "2.3"],
        "migration_at": [now - 90.001, now + .001, None, False, "soon", float("nan"), float("inf")],
        "observed_at": [now - 90.001, now + .001, None, False, "soon", float("nan"), float("inf")],
    }
    rejected = {}
    for field, values in refusals.items():
        for value in values:
            check(selected(token(**{field: value})) is None, field)
        rejected[field] = len(values)
    for field in ("mint_decimals", "observed_at", "migration_at", "migration_source", "mint_check"):
        c = token()
        delattr(c, field)
        check(selected(c) is None, "absent " + field)

    check(selected(token(pair="other_pool", migration_pool="other_pool")) is None, "noncanonical pair")
    invalid_time = [None, True, 0, -1, "now", float("nan"), float("inf")]
    for stamp in invalid_time:
        check(selected(token(), now=stamp) is None, "wall time")
    invalid_rate = [None, True, "1.0", 0, .994999, 1.005001, float("nan"), float("inf")]
    for unverified in invalid_rate:
        check(selected(token(), rate=unverified) is None, "no book-price substitution")
    for edge in (.995, 1.005):
        check(selected(token(), rate=edge) == edge, "inclusive rate band")

    def broken(*_):
        raise ValueError("artificial missing proof")

    for cb in ("eligible", "priced"):
        for fn in (broken, lambda *_: 1, lambda *_: False):
            check(selected(token(), **{cb: fn}) is None, "unverified " + cb)
    return dict(reference_facts=ref["verify"](), proposed_only=True, verified_direct_rate=rate,
                origin_failures_v2_corrected_v3=failed_old, valid_tokens=list(allowed),
                invalid_candidate_values=rejected, missing_attributes=5, noncanonical_pair=1,
                invalid_rates=len(invalid_rate), inclusive_rate_bounds=2,
                invalid_clock_values=len(invalid_time), callback_refusals=6,
                missing_rate_accepted=False, historical_book_rate=1, wrapper_exercised=False,
                canonical_address="artificial pool predicate", requests=0)


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
