"""Anonymous inert checks. Never load the candidate or any of its dependencies."""
import ast
from hashlib import sha256
from types import SimpleNamespace as Box


# Hashes of selected reviewed Python 3.12 AST fragments, stripped of locations.
PINS = {
    "elapsed": "66ce1de5eec28940b65f194f05d10d8af83840660c1aafc1ce2d8ac1c5e3bba2",
    "rescue": "98c40ed80f4fde9e271d0c9b5656d5abc71c633cbeb1f2f12e0bff05b0de2039",
    "outcome": "a3bfd31ad47926d4eab8a6b1cf6342ef9d1b40b04c4bc3e91c42408e4edabbbf",
}


def proof(source):
    tree = ast.parse(source)
    classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}

    def member(scope, name):
        return next(n for n in scope.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and n.name == name)

    run = member(classes["Attempt"], "run")
    outcome = next(n for n in ast.walk(run) if isinstance(n, ast.If)
                   and ast.unparse(n.test) == "not self.quote.quote_full")
    isolated = {"elapsed": member(tree, "elapsed"), "rescue": member(classes["Study"], "rescue"),
                "outcome": outcome}
    for name, node in isolated.items():
        if sha256(ast.dump(node).encode()).hexdigest() != PINS[name]:
            raise ValueError("review changed fragment before isolated testing: "+name)

    def need(ok):
        if not ok:
            raise AssertionError("fictional clocks reversed")

    # Only two pure helpers and the isolated decision block can execute. The
    # projected receipt and all external conditions are invented values.
    ctx = dict(__builtins__={}, max=max, min=min, dict=dict, list=list, need=need,
               us=lambda: 30_000_000, explain=lambda status, codes: "response", codes=())
    for node in (isolated["elapsed"], isolated["rescue"]):
        exec(compile(ast.Module([node], []), "<inert helper>", "exec"), ctx)
    branch = compile(ast.Module([outcome], []), "<outcome only>", "exec")

    def when(us):
        return (us + 1_000_000, us*1000)

    def classify(entry, finish, rejected=""):
        item = Box(phase=when(0), entry=when(entry), end=when(finish), failed=None,
                   valid=lambda _: True, guard=lambda: True, quote=Box(
                       quote_full=not rejected, quote_status=rejected),
                   pair=Box(fail=lambda event, reason: dict(event=event, reason=reason)))
        exec(branch, ctx, dict(self=item))
        return item.failed

    before = classify(9_000_000, 19_999_999)
    batch = classify(9_000_000, 20_000_000)
    pair = classify(1_000_000, 13_000_001)
    refusal = classify(9_000_000, 20_000_000, "exit refused")
    # If a later exception interrupts assembly, a recorded rejection survives,
    # an unreconciled slot stays pending and a partial success loses validation.
    rows = {i: dict(slot=i, preflight=True, attempt=None) for i in (1, 2, 3)}
    rows[3]["attempt"] = dict(event="pair", checks_ok=True, fresh_now=True)
    box = Box(current=dict(position=1, rows=[], review_us=None), details=[],
              f=Box(until_us=40_000_000), pending=rows,
              enrolled={1: Box(failed=refusal, issued=2)})
    restored = ctx["rescue"](box, 1)["rows"]
    collect = ast.unparse(member(classes["Study"], "collect"))
    receive = ast.unparse(member(classes["Attempt"], "receive"))
    session = ast.unparse(member(tree, "session"))
    guards = ast.unparse(member(classes["Attempt"], "guard"))
    checks = {
        "regular_completion": before is None,
        "late_pair": pair == {"event": "expired", "reason": "pair_elapsed"},
        "late_batch": batch["event"] == "expired",
        "refusal_first": refusal["event"] == "sale_refused",
        "preserve_rows": len(restored) == 3 and all(r["preflight"] for r in restored),
        "preserve_refusal": restored[0]["attempt"] == refusal,
        "pending_missing": restored[1]["attempt"] is None,
        "no_partial_success": restored[2]["attempt"] == dict(event="pair", checks_ok=False, fresh_now=False),
        "assign_before_read": collect.index("tests[slot] = item") < collect.index("await item.run()"),
        "disarmed": "REFERENCE['reference_only'] is True" in guards and "REFERENCE['funded'] is False" in guards,
        "credential_free_client": all(s in session for s in ("auth=None", "trust_env=False", "follow_redirects=False"))
                                  and "auth is None" in receive,
        "single_dispatch_site": ast.unparse(run).count("await route.dispatch(") == 1 and "not self.applied" in ast.unparse(run),
        "no_direct_fee_gate": "fee" not in (collect+ast.unparse(run)).lower(),
    }
    if not all(checks.values()):
        raise AssertionError([k for k in checks if not checks[k]])
    return dict(checks=len(checks), synthetic=True, first_discrepancy=dict(
        elapsed_batch_us=20_000_000, elapsed_pair_us=11_000_000,
        expected="batch_elapsed", reported=batch["reason"], event=batch["event"]),
        decision="The completed pair remains late. Its batch-only expiry is attributed to the pair.",
        disproof="At 19,999,999 microseconds the completion passes the timing branch. One microsecond later it expires even though the pair itself took only 11 seconds.",
        next_test="Separate the batch and pair expiry reasons before exporting. Preserve a known refusal first.",
        limit="Local projection only. Pinned bind_pair captures a nullable snapshot without calling its guard. A normal refusal alone does not induce an exception. No remote or provider behavior tested.",
        credit_added=0, verified_trades=0, live_authority=False)
