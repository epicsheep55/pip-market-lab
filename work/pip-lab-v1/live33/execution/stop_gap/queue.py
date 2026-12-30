"""PIP-461. One ordinary sale added by HTTP token recovery. No bridge retries.

All three candidates begin waiting at zero. The common lock covers both legs.
The body is available with the headers, so the recovery itself adds no read
delay. Every alleged price check after the HTTP gate is assumed to pass.
Numbers are integer milliseconds. There are no requests, tasks or clocks.
"""
import ast
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
GAP, BATCH, REQUEST, LEG, AGE = 2100, 20000, 4000, 4500, 12000


def policy():
    scanner = run_path(str(HERE / "audit.py"))
    header = run_path(str(HERE / "headers.py"))
    one = scanner["one"]
    src = scanner["source"]("entry_quotes.py")
    for line, cap in ((22, GAP), (23, BATCH), (24, LEG)):
        assert ast.literal_eval(one(src, ast.Assign, line).value) * 1000 == cap
    lock = one(src, ast.AsyncWith, 400)
    assert [ast.unparse(x.context_expr) for x in lock.items] == [
        "asyncio.timeout(_BATCH_SECONDS)", "pace.lock"]
    assert ast.unparse(one(src, ast.Assign, 261)) == "pace.due = time.monotonic() + _GAP"
    assert ast.unparse(one(src, ast.If, 420).test) == "not at <= back_at <= now <= at + 12"
    before, recovered = header["guards"]()  # pins archived market_checks.py bytes
    http = ast.parse(header["SOURCE"].read_bytes())
    timeout, stream = one(http, ast.AsyncWith, 63).items
    assert timeout.context_expr.args[0].value * 1000 == LEG
    assert next(k.value.value for k in stream.context_expr.keywords if k.arg == "timeout") * 1000 == REQUEST
    for rule in (before, recovered):
        assert header["verdict"](rule, encoding="identity") == "pass"
    mixed = tuple(header["verdict"](rule, encoding="Identity") for rule in (before, recovered))
    assert mixed == ("stale or invalid response", "pass")
    return tuple(v == "pass" for v in mixed)


def schedule(a_buy_accepted, ordinary, c_sale):
    legs = ["A.buy"] + (["A.sale"] if a_buy_accepted else []) + [
        "B.buy", "B.sale", "C.buy", "C.sale"]
    due = free = 0
    starts, pairs = {}, []
    for name in legs:
        start = max(free, due)
        duration = c_sale if name == "C.sale" else ordinary
        assert 0 < duration < REQUEST < LEG and start < BATCH
        starts[name] = start
        due, free = start + GAP, start + duration
        if name.endswith(".sale"):
            assert free - starts[name[0] + ".buy"] <= AGE
            if free < BATCH:
                pairs.append(name[0])
            else:
                assert name == "C.sale"
    return dict(starts=len(starts), pairs="".join(pairs), c_buy=starts["C.buy"],
                c_sale=starts["C.sale"], c_required_finish=free,
                c_completed=free if free < BATCH else None)


def check():
    original, repaired = policy()
    examples = {}
    for label, normal, last, old_end, new_end in (
        ("fast", 100, 100, 8500, 10600),
        ("just_inside", 3300, 3499, 16699, 19999),
        ("deadline", 3300, 3500, 16700, 20000),
        ("just_outside", 3300, 3501, 16701, 20001),
        ("slow", 3500, 3500, 17500, 21000),
    ):
        old, new = (schedule(admit, normal, last) for admit in (original, repaired))
        assert (old["starts"], new["starts"]) == (5, 6)
        assert old["pairs"] == "BC" and old["c_completed"] == old_end
        assert new["c_required_finish"] == new_end
        assert new["c_completed"] == (new_end if new_end < BATCH else None)
        assert new["pairs"] == ("ABC" if new_end < BATCH else "AB")
        assert new["c_buy"] - old["c_buy"] == max(normal, GAP)
        examples[label] = [old, new]
    return dict(unit="ms", order=["original", "recovered"], retries=0, synthetic=True,
                examples=examples)


if __name__ == "__main__":
    print(json.dumps(check(), separators=(",", ":")))
