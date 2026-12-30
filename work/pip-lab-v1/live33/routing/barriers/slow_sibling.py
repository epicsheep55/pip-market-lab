"""PIP-465. Two synthetic candidates and one common prequote completion barrier.

Read only the relevant source syntax. No scanner imports, clock reads, waits,
requests or price creation. The result is eligibility at the sale gate alone.
"""

import ast
import json
from pathlib import Path
from types import SimpleNamespace


APP = Path(__file__).resolve().parents[5] / "outputs" / "crypto_consensus"


def require(test, message):
    if not test:
        raise AssertionError(message)


def one(items, label):
    rows = list(items)
    require(len(rows) == 1, f"Expected one {label}, got {len(rows)}")
    return rows[0]


def source(path):
    return ast.parse((APP / path).read_text(encoding="utf-8-sig"))


def definition(module, name):
    return one((n for n in module.body if getattr(n, "name", "") == name), name)


def same(node, expression):
    return ast.dump(node) == ast.dump(ast.parse(expression, mode="eval").body)


# Project only the four pure evidence checks. Compare the signatures and
# bodies structurally to installed source before using any of these copies.
def number(x: object, low: float = 0, high: float = 1e20) -> bool:
    return type(x) in (int, float) and low <= x <= high


def fresh(stamp, now: float, limit: int) -> bool:
    return number(stamp) and 0 <= now - stamp <= limit


def count(x, minimum=0, maximum=1_000_000_000) -> bool:
    return type(x) is int and minimum <= x <= maximum


MAX_AGE = 120


def recent_sale(c: object, now: float) -> bool:
    return (bool(c.mint and c.pair and c.creator) and count(c.seller_wallets, 1)
            and fresh(c.flow_at, now, MAX_AGE) and fresh(c.sale_at, now, MAX_AGE)
            and c.sale_at <= c.flow_at)


def verify_projection():
    local = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for path, names in (("agents/common.py", ("number", "fresh")),
                        ("agents/proof.py", ("count", "recent_sale"))):
        module = source(path)
        for name in names:
            original = definition(module, name)
            projected = definition(local, name)
            if ast.get_docstring(original) is not None:
                original.body.pop(0)
            if name == "recent_sale":
                # Type annotations do not participate in these boolean tests.
                original.args.args[0].annotation = projected.args.args[0].annotation
            require(ast.dump(original) == ast.dump(projected), f"Changed {name} predicate")
    threshold = one((n.value for n in source("core/models.py").body
                     if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "MAX_AGE"),
                    "sale age bound")
    require(ast.literal_eval(threshold) == MAX_AGE, "Sale age bound changed")
    pipeline = definition(source("core/pipeline.py"), "Pipeline")
    process = definition(pipeline, "process")
    assigns = {ast.unparse(n.targets[0]): n for n in process.body if isinstance(n, ast.Assign)}
    barrier = assigns["(tokens, social_status, sizes, _)"]
    before = assigns["quote_time"]
    routes = assigns["routed"]
    require(barrier.lineno < before.lineno < routes.lineno
            and isinstance(barrier.value, ast.Await)
            and same(barrier.value.value.func, "asyncio.gather")
            and same(barrier.value.value.args[0],
                     "asyncio.gather(*(self._complete(client, c) for c in candidates))")
            and same(before.value, "clock()")
            and same(routes.value, "await asyncio.gather(*(self._routes(client, tokens[i], "
                     "book, defer=i in deferred) for i in order))"), "Prequote order changed")
    route = definition(pipeline, "_routes")
    guard = one((n for n in ast.walk(route) if isinstance(n, ast.If)
                 and same(n.test, "not recent_sale(token, time.time())")), "current sale gate")
    require(ast.literal_eval(guard.body[0].value) ==
            "Quote skipped · no verified recent independent sale", "Sale refusal changed")
    migration = definition(definition(pipeline, "_complete"), "migration")
    limit = one((n for n in ast.walk(migration) if isinstance(n, ast.Call)
                 and same(n.func, "asyncio.timeout")), "migration timeout")
    seconds = ast.literal_eval(limit.args[0])
    require(seconds == 6, "Migration timing changed")
    return seconds


def check():
    limit = verify_projection()
    start = 1000.0
    cases = [
        # name, first sale's initial age, sibling duration, pass before, pass at dispatch
        ("fast", 116, 0.5, True, True),
        ("below", 116, 3.875, True, True),
        ("inclusive", 116, 4, True, True),
        ("crossed", 116, 4.125, True, False),
        ("headroom", 100, 4.125, True, True),
        ("already_expired", 121, 4.125, False, False),
    ]
    rows = []
    for name, initial, delay, before, after in cases:
        require(0 <= delay < limit, "Synthetic completion beyond migration limit")
        pair = [SimpleNamespace(mint=key, pair=key, creator="synthetic", seller_wallets=1,
                                flow_at=start, sale_at=start-age, observed_at=start)
                for key, age in (("A", initial), ("B", 0))]
        first, sibling = pair
        # All other gates pass. All other tasks finish by A's 0.5 second
        # completion. The two concurrent completions join at the later time.
        joined = start + max(0.5, delay)
        actual = [recent_sale(c, joined) for c in pair]
        require(recent_sale(first, start) is before and actual == [after, True], name)
        require(fresh(first.flow_at, joined, MAX_AGE)
                and fresh(first.observed_at, joined, MAX_AGE), "Unrelated stale evidence")
        # A newer observation alone may never grant a new sale timestamp.
        reobserved = SimpleNamespace(**{**vars(first), "observed_at": joined, "flow_at": joined})
        require(reobserved.sale_at == first.sale_at and recent_sale(reobserved, joined) is after,
                "New pool or flow evidence changed independent sale eligibility")
        rows.append(dict(case=name, wait=joined-start, sale_age=joined-first.sale_at,
                         initial_pass=before, first_pass=actual[0], sibling_pass=actual[1]))
    return {"max_age_seconds": MAX_AGE, "migration_timeout_seconds": limit, "cases": rows}


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
