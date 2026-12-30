"""Adversarial projections of the synthetic reader fixtures. Nothing is written."""
from hashlib import sha256
from pathlib import Path


HERE = Path(__file__).resolve().parent


def need(condition, message):
    if not condition:
        raise AssertionError(message)


def legacy_projection():
    # Use the frozen implementation and its own pinned schema helpers.
    raw = (HERE / "Failed-projection.txt").read_bytes()
    need(sha256(raw).hexdigest() ==
         "64e319db2167a2e5ec575b4aba990f200444b4cec6806c79ad5ae18b431b4302",
         "old projection changed")
    namespace = {"__file__": str(HERE.parent / "diagnostic.py")}
    exec(compile(raw, "<retained rejection guard>", "exec"), namespace)
    return namespace["extract"]


def check(capture, code, detail, diagnostic):
    old = legacy_projection()
    prior = (HERE / "Initial-observer.txt").read_bytes()
    need(sha256(prior).hexdigest() ==
         "1e26514acfc46ed45a68f0c945a96647af91a806b62e6ee5c1550c7a82e26b9d"
         and b'audited = step["swapInfo"]["ammKey"] == candidate.pair' in prior,
         "old observer changed")
    extract = diagnostic["extract"]
    invalid = diagnostic["invalid"]()
    total = dict(entry_row_swaps=0, exit_row_swaps=0, equivalent_label_pairs=0,
                 legacy_wrong_stage=0, legacy_hop_errors=0, wrong_side=0,
                 preview_setup_reversals=0, simultaneous_split_and_pool=0)

    def replay(name, **kw):
        scan, legs, _ = capture(code, detail, diagnostic, name, **kw)
        return scan, legs

    def reject(scan, legs):
        need(extract(scan, legs) == invalid, "contradiction survived")

    def legacy_error(scan, legs):
        need(old(scan, legs)["result"] == "refused", "legacy negative control")
        reject(scan, legs)
        total["legacy_wrong_stage"] += 1

    def swap_equal(a, b):
        # Public scan fields agree exactly apart from the opaque invocation identities.
        need(all(a[0][key] == b[0][key] for key in a[0] if key not in ("run", "ticket")),
             "controls differ in public fields")
        need(extract(*a) != extract(*b), "distinct failures collapsed")
        total["equivalent_label_pairs"] += 1
        for (scan, legs), (_, other) in ((a, b), (b, a)):
            for i, stranger in enumerate(other):
                # Full foreign event, then match only one identity at a time.
                for partial in ({}, {"run": scan["run"]}, {"ticket": scan["ticket"]}):
                    mixed = legs.copy()
                    mixed[i] = dict(stranger, **partial)
                    reject(scan, mixed)
                    total[stranger["side"] + "_row_swaps"] += 1

    swap_equal(replay("before_exit"), replay("after_exit"))
    for side, case in (("entry", "bad_basis"), ("exit", "exit_basis")):
        swap_equal(replay(case), replay(case, fault="second_split"))
        swap_equal(replay(case, inject=(side, "age_over_limit")),
                   replay(case, inject=(side, "header_invalid")))

        scan, legs = replay(case, fault="split_and_pool")
        out = extract(scan, legs)
        need((out["result"], out["leg"], out["split"], out["hop"]) ==
             ("refused", side, "bps_null", "audited"), "pool check displaced split")
        # The archived observer incorrectly compared the unvalidated pool.
        # The same input is now guarded inside capture at the first raise.
        total["simultaneous_split_and_pool"] += 1
        total["legacy_hop_errors"] += 1

        observed = {}
        for fault, phase, reason in (("pool", "route", "wrong_pool"),
                                     ("rate limited", "request", "rate_limit"),
                                     ("on cooldown", "request", "cooldown"),
                                     ("client", "preflight", "setup"),
                                     ("invalid endpoint", "request", "setup"),
                                     ("estimate", "route", "estimate_impact")):
            scan, legs = replay(case, fault=fault)
            result = extract(scan, legs)
            need((result["result"], result["stage"], result["reason"]) ==
                 ("refused", phase, side + "_" + reason), side + " " + fault)
            observed[fault] = (scan, legs)
            if fault != "estimate":
                other = "entry" if side == "exit" else "exit"
                reject(dict(scan, quote_status=other + scan["quote_status"][len(side):]), legs)
                total["wrong_side"] += 1

        for original, alternate in (("pool", "rate limited"), ("rate limited", "pool"),
                                    ("pool", "on cooldown"), ("client", "invalid endpoint"),
                                    ("invalid endpoint", "client")):
            scan, legs = observed[original]
            legacy_error(dict(scan, quote_status=observed[alternate][0]["quote_status"]), legs)

        if side == "entry":
            # These two labels occur even before the first _leg. Model them as
            # local preflight, never as a successful entry or invoked supplier.
            scan, legs = observed["client"]
            for label in ("entry public preview unavailable", "entry unverified route preview market"):
                preview = dict(scan, quote_status=label)
                need(extract(preview, legs)["stage"] == "preflight", "preview setup lost")
                request, invoked = observed["invalid endpoint"]
                legacy_error(dict(request, quote_status=label), invoked)
                total["preview_setup_reversals"] += 1
            # Preview ImpactLimit raises during measure, before any minimum returns.
            scan, legs = observed["estimate"]
            legacy_error(scan, [dict(legs[0], phase="accepted", minimum=legs[0]["debit"])])
    return total

