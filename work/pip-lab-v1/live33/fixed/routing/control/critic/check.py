"""Independent timing and proof parity checks. No scanner, transport or live prices."""
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
H = runpy.run_path(str(HERE / "harness.py"))
exercise, require = H["exercise"], H["require"]
METHODS = ("Order", "Build")
GAP = 2_100_000_000
COUNTS = (0, 0, 1, 1, 2, 2)
TRACE = ["guard1", "point", "guard2", "get1", "response1", "guard3",
         "sleep", "guard4", "get2", "response2", "guard5", "guard6"]


def verify(test, method, calls, success=False, reason=""):
    row = test.row
    require(len(test.starts) == calls and row.quote_full is success,
            (method, calls, row.quote_status, test.events, test.starts))
    if len(test.starts) == 2:
        require(test.starts[1] - test.starts[0] >= GAP, ("pacing", test.starts))
    if success:
        require(test.guards == 6 and test.review is True and row.quote_status == "verified"
                and row.quote_usdc_price == H["RATE"] and row.entry_quote_raw == 500000
                and row.tokens_quote_raw == (24815000 if method == "Order" else 24812500)
                and row.return_quote_raw == (486374 if method == "Order" else 486325),
                (method, "unbound result", test.events))
    else:
        require(row.quote_status != "verified" and reason in row.quote_status
                and all(getattr(row, k) is None for k in ("quote_at", "exit_quote_at",
                        "entry_quote_raw", "tokens_quote_raw", "return_quote_raw",
                        "impact_pct", "quote_usdc_price"))
                and not row.quote_pool and not row.quote_mint_in_scope,
                ("partial or mislabeled", method, reason, row.quote_status, test.events))


def check():
    old = H["environment"](original=True)
    verify(exercise(old, "Order"), "Order", 0, reason="invalid reference preview")
    # This records only entry into the synthetic request function, never an HTTP start.
    verify(exercise(old, "Build", cooldown=2), "Build", 2, True)
    env = H["environment"]()
    totals = {}
    for method in METHODS:
        count = dict(control=0, guard_failure=0, proof_expiry=0, clocks=0, adverse=0)

        def run(bucket, calls, success=False, reason="", **options):
            result = exercise(env, method, **options)
            verify(result, method, calls, success, reason)
            count[bucket] += 1
            return result

        good = run("control", 2, True)
        require(good.events == TRACE and good.starts == [0, GAP], ("unexpected ordering", good.events))
        for index, before in enumerate(COUNTS, 1):
            for fault in ("false", "throw", "truthy"):
                outcome = run("guard_failure", before, reason="expired market evidence",
                              reject=index, fault=fault)
                require(outcome.guards == index and outcome.events == TRACE[:TRACE.index("guard"+str(index))+1],
                        ("wrong guard order", method, index, outcome.events))
            # Only monotonic time moves. The tested deadline is exact at the
            # start of the chosen guard. One ns of local work exhausts it.
            for field, ttl in (("mint_age", 30), ("rate_age", 60), ("migration_age", 90), ("pool_age", 90)):
                age = ttl if index <= 3 else ttl - 2.1
                outcome = run("proof_expiry", before, reason="expired market evidence",
                              freeze_wall=True, guard_delay={index: 1}, **{field: age})
                require(outcome.guards == index, (method, field, index, outcome.events))
        for field, ttl in (("mint_age", 30), ("rate_age", 60), ("migration_age", 90), ("pool_age", 90)):
            for count_before, delay, age in (
                    (0, dict(queue=1), ttl), (0, dict(gap=1), ttl),
                    (1, dict(duration=(1, 0)), ttl),
                    (1, {}, ttl - 2.1 + .000000001),
                    (2, dict(duration=(0, 1)), ttl - 2.1)):
                run("proof_expiry", count_before, reason="expired market evidence",
                    freeze_wall=True, **{field: age}, **delay)
            run("control", 2, True, freeze_wall=True, **{field: ttl - 2.1})
        run("clocks", 0, reason="cooldown", gap=1, cooldown=1)
        run("clocks", 1, reason="cooldown", cooldown=2)
        run("clocks", 0, reason="pacing", gap=1, early_wake=True)
        run("clocks", 1, reason="pacing", early_wake=True)
        run("clocks", 0, reason="timed out", queue=20_000_000_000)
        run("clocks", 1, reason="timed out", queue=17_900_000_000)
        run("clocks", 2, True, queue=17_899_999_999)
        run("clocks", 2, reason="timed out", queue=17_899_999_999, guard_delay={6: 1})
        run("clocks", 2, True, duration=(0, 9_900_000_000), freeze_wall=True)
        run("clocks", 2, reason="expired round trip", duration=(0, 9_900_000_001), freeze_wall=True)
        run("clocks", 1, reason="expired round trip", duration=(12_000_000_001, 0), freeze_wall=True)
        run("clocks", 2, True, guard_delay={2: 100_000_000})
        run("adverse", 0, reason="public preview unavailable", no_point=True)
        for leg in (1, 2):
            run("adverse", leg, reason="HTTP 429", refusal=leg)
            run("adverse", leg, reason="bridge mismatch", mismatch=leg)
            for above in ("0.0100000000000000001", "-0.011"):
                ratios = ["0.001", "0.001"]
                ratios[leg - 1] = above
                run("adverse", leg, reason="Impact", impact=ratios)
        run("control", 2, True, impact=("-0.010", "0.010"))
        totals[method] = count
    require(totals["Order"] == totals["Build"], "different coverage")
    return dict(per_method=totals["Order"], methods=2, total=sum(totals["Order"].values()) * 2,
                guarded_order_originally_refused=True, original_build_reader_missed_cooldown=True,
                network_requests=0)


if __name__ == "__main__":
    print(check())
