"""PIP-461. Independently bound the after-body change to four captured values and one guard."""
import ast
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
BASE = HERE.parents[3] / "progress50/steps/screen/before/data/market_checks.py"
TRIAL = HERE.parent / "data/market_checks.py"
OLD = "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107"
NEW = "65acf1deecaf8cc8637b98f82b8e4b1c2150732d63e27a878492b63b82094f24"


def request(tree):
    fn, = (n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "_request")
    return fn


def stream(fn):
    block, = (n for n in ast.walk(fn) if isinstance(n, ast.AsyncWith))
    return block


def permitted_tree(baseline):
    """Start from the reference tree and construct the only permitted change."""
    tree = deepcopy(baseline)
    block = stream(request(tree))
    rate, status, guard, buffer, loop = block.body
    assert ast.unparse(rate.test) == "r.status_code == 429"
    assert ast.unparse(status.test) == "r.status_code != 200"
    assert isinstance(loop, ast.AsyncFor) and ast.unparse(loop.iter) == "r.aiter_bytes(16384)"
    assert ast.unparse(loop.body[-1].test) == "len(body) > _LIMIT"
    age, _, _, date = guard.test.operand.values
    assert ast.unparse(age) == "0 <= int(r.headers.get('age', '0')) <= ttl"
    assert ast.unparse(date) == "-5 <= time.time() - parsedate_to_datetime(r.headers['date']).timestamp() <= ttl"
    captured_age = ast.Assign(targets=[ast.Name("age", ast.Store())], value=age.comparators[0])
    age.comparators[0] = ast.Name("age", ast.Load())
    date.comparators[0] = ast.NamedExpr(ast.Name("date_age", ast.Store()), date.comparators[0])
    capture = ast.parse("headers_ns = time.monotonic_ns()").body
    after = ast.parse(
        "elapsed_ns = time.monotonic_ns() - headers_ns\n"
        "if elapsed_ns < 0 or max(age, date_age) + elapsed_ns / 1000000000 > ttl:\n"
        "    raise Unavailable('stale or invalid response')\n"
    ).body
    block.body = [rate, status, *capture, captured_age, guard, buffer, loop, *after]
    return tree


def check():
    old, new = BASE.read_bytes(), TRIAL.read_bytes()
    assert sha256(old).hexdigest() == OLD and sha256(new).hexdigest() == NEW
    base, trial = ast.parse(old), ast.parse(new)
    # Ignore locations and comments only. This checks every node, including unrelated functions.
    expected = ast.dump(permitted_tree(base))
    assert ast.dump(trial) == expected
    original, proposed = request(base), request(trial)
    previous, current = stream(original), stream(proposed)
    assert ast.dump(previous.items[0]) == ast.dump(current.items[0])
    assert ast.dump(previous.items[1]) == ast.dump(current.items[1])
    assert ast.unparse(current.items[0].context_expr) == "asyncio.timeout(4.5)"
    assert [ast.dump(n) for n in previous.body[:2]] == [ast.dump(n) for n in current.body[:2]]
    assert ast.dump(previous.body[-1]) == ast.dump(current.body[-3])
    assert ast.dump(original.body[0].body[-3]) == ast.dump(proposed.body[0].body[-3])
    assert isinstance(current.body[-1], ast.If)
    assert not any(isinstance(n, ast.Await) for n in current.body[-2:])
    assert sum(isinstance(n, ast.Call) and ast.unparse(n.func) == "client.stream"
               for n in ast.walk(proposed)) == 1
    # Negative controls compare trees directly, independent of the byte fingerprint.
    changes = (("status_code == 429", "status_code == 428"),
               ("max(10, delay)", "max(11, delay)"),
               ("asyncio.timeout(4.5)", "asyncio.timeout(5)"),
               ("timeout=4,", "timeout=6,"),
               ("len(body) > _LIMIT", "len(body) >= _LIMIT"),
               ("Decimal if url == QUOTE else float", "float"),
               ("elapsed_ns < 0", "elapsed_ns <= 0"),
               ("client.stream(", "client.stream(client.stream(), "),
               ("ttl=60,", "ttl=61,"))
    text = new.decode("utf-8-sig")
    for find, replace in changes:
        assert text.count(find) == 1, find
        assert ast.dump(ast.parse(text.replace(find, replace))) != expected, find
    return dict(baseline=OLD, candidate=NEW, whole_module_match=True, changed_function="_request",
                guards_after_eof=1, endpoint_condition_added=False, stream_calls=1,
                rejected_mutations=len(changes), public_requests_made=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
