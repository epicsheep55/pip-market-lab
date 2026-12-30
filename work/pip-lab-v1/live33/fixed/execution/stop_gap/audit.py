"""Two public Build envelopes and their dispatch clocks. Synthetic inputs only."""
from __future__ import annotations
import ast
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace as NS


DATA = Path(__file__).resolve().parents[3] / "operator/trial02/data"
PINS = {
    "entry_quotes": "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
    "route_preview": "efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b",
    "market_checks": "776495955165b571232ebebf9cc0ee37fda6de89f77cbb145154b315ac893635",
}


def tree(name):
    raw = (DATA / (name + ".py")).read_bytes()
    assert sha256(raw).hexdigest() == PINS[name], name
    return ast.parse(raw)


def at(module, kind, line):
    n, = [n for n in ast.walk(module) if isinstance(n, kind) and n.lineno == line]
    return n


def subset(module, names, env):
    nodes = []
    for item in module.body:
        name = item.targets[0].id if isinstance(item, ast.Assign) else getattr(item, "name", "")
        if name in names:
            nodes.append(item)
    assert len(nodes) == len(names)
    assert not any(isinstance(n, (ast.Import, ast.ImportFrom)) for item in nodes for n in ast.walk(item))
    exec(compile(ast.Module(nodes, []), "<trial02 scanner>", "exec"), env)


class Refusal(Exception):
    pass


def dummy_tests():
    """Control flow only. No randomness or real point computation."""
    draws = []

    class Point:
        def __init__(self, index):
            self.index = index

        def is_on_curve(self):
            return self.index != 1

        def __bytes__(self):
            return bytes(32) if self.index == 2 else b"x" * 32

        def __str__(self):
            return f"artificial-{self.index}"

    def draw(width):
        assert width == 32
        draws.append(width)
        return len(draws)

    env = dict(os=NS(urandom=draw), Pubkey=NS(from_bytes=Point), Unavailable=Refusal)
    subset(tree("route_preview"), {"placeholder"}, env)
    assert env["placeholder"]() == "artificial-3"
    assert env["placeholder"]() == "artificial-4"
    draws.clear()
    env["Pubkey"] = NS(from_bytes=lambda _: Point(2))
    try:
        env["placeholder"]()
    except Refusal as exc:
        assert str(exc) == "public preview unavailable" and len(draws) == 32
    else:
        raise AssertionError("all-zero stand-ins must not be used")
    return len(draws)


def expected_envelopes(point, src, dst, dexes):
    return [dict(inputMint=a, outputMint=b, amount=str(n), taker=point, slippageBps="75",
                 maxAccounts="36", dynamicSwap="false", transactionVersion="0",
                 wrapAndUnwrapSol="false", dexes=dexes)
            for a, b, n in ((src, dst, 500000), (dst, src, 496250))]


def contracts():
    e, m = tree("entry_quotes"), tree("market_checks")
    p = dict(DEXES="artificial-venue-list")
    subset(tree("route_preview"), {"params", "BUILD", "SLIP"}, p)
    assert p["BUILD"] == "https://api.jup.ag/swap/v2/build" and p["SLIP"] == 75
    expected = expected_envelopes("artificial", "stable", "asset", p["DEXES"])
    observed = [p["params"]("artificial", a, b, n) for a, b, n in
                (("stable", "asset", 500000), ("asset", "stable", 496250))]
    assert observed == expected
    assert ast.unparse(at(e, ast.Assign, 256).value) == "route_preview.BUILD if preview_point else QUOTE"
    assert ast.unparse(at(e, ast.Assign, 405).value) == "route_preview.placeholder() if preview else ''"
    dispatch = at(e, ast.Await, 268).value
    assert [ast.unparse(a) for a in dispatch.args] == ["client", "'GET'", "endpoint"]
    assert {k.arg: ast.unparse(k.value) for k in dispatch.keywords} == {
        "ttl": "8", "auth": "None", "params": "route_preview.params(preview_point, src, dst, raw)"}
    for line, inputs in ((406, ["USDC", "c.mint", "int(units)"]), (415, ["c.mint", "USDC", "tokens"])):
        leg = at(e, ast.Await, line).value
        assert [ast.unparse(a) for a in leg.args[3:]] == inputs
        assert {k.arg: ast.unparse(k.value) for k in leg.keywords}["preview_point"] == "point"
    assert ast.unparse(at(e, ast.Return, 274).value) == "(at, minimum, impact)"
    assert ast.unparse(at(e, ast.Assign, 262).value) == "time.time()"
    assert [ast.literal_eval(at(e, ast.Assign, i).value) for i in (22, 23, 24)] == [2.1, 20, 4.5]
    timeout, stream = at(m, ast.AsyncWith, 64).items
    assert ast.unparse(timeout.context_expr) == "asyncio.timeout(4.5)"
    opts = {k.arg: ast.literal_eval(k.value) for k in stream.context_expr.keywords if k.arg}
    assert opts == dict(timeout=4, follow_redirects=False,
                        headers={"Cache-Control": "no-cache", "Accept-Encoding": "identity"})
    assert ast.unparse(at(e, ast.If, 420).test) == "not at <= back_at <= now <= at + 12"
    return dummy_tests()


def oracle(latency_ms, decode_ms):
    """Two ordinary successful transport responses, no lock wait or retries."""
    assert all(0 <= value < 4000 for value in latency_ms)
    assert all(value >= 0 for value in decode_ms)
    sale_start = max(2100, latency_ms[0] + decode_ms[0])
    finish = sale_start + latency_ms[1] + decode_ms[1]
    assert finish < 20000
    return sale_start, finish, finish <= 12000


TIMES = (
    ((100, 100), (0, 0)),                  # pacing dominates
    ((3800, 3800), (0, 0)),                # transport dominates
    ((100, 100), (1999, 0)),               # decode fits into the normal spacing
    ((100, 100), (2001, 0)),               # sale slides 1 ms
    ((3750, 3750), (0, 4499)),             # one millisecond inside
    ((3750, 3750), (0, 4500)),             # exactly 12 seconds
    ((3750, 3750), (0, 4501)),             # one millisecond outside
    ((3750, 3750), (4501, 0)),             # same total, pressure on the buy
)


def boundaries():
    entry = tree("entry_quotes")
    test = compile(ast.Expression(at(entry, ast.If, 420).test), "<completion>", "eval")
    eligible = compile(ast.Expression(at(entry, ast.If, 422).test), "<market age>", "eval")
    expected = []
    for latency, decode in TIMES:
        sale, finish, ok = oracle(latency, decode)
        start = 1_700_000_000
        result = not eval(test, dict(at=start, back_at=start + sale/1000, now=start + finish/1000))
        assert result == ok
        expected.append((sale, finish, ok))
    assert expected == [(2100, 2200, True), (3800, 7600, True),
                        (2100, 2200, True), (2101, 2201, True),
                        (3750, 11999, True), (3750, 12000, True),
                        (3750, 12001, False), (8251, 12001, False)]
    # Both legs can start while market evidence is valid, yet completion must recheck it.
    fake = NS(eligible=lambda c, now: now <= c.expiry)
    token = NS(expiry=start + 2.15)
    for offset, rejected in ((0, False), (2.1, False), (2.2, True)):
        assert eval(eligible, dict(route_preview=fake, point="dummy", now=start+offset,
                                   c=token)) is rejected
    return expected


def check():
    point_limit = contracts()
    expected = boundaries()
    body = compile(ast.Expression(at(tree("market_checks"), ast.If, 94).test), "<EOF>", "eval")
    for age, date in ((7, 0), (0, 7)):
        for duration, held in ((1_000_000_000, False), (1_000_001_000, True)):
            assert eval(body, dict(age=age, date_age=date, elapsed_ns=duration, ttl=8)) is held
    return dict(synthetic=True, requested_raw=[500000, 496250], placeholder_limit=point_limit,
                timing_cases=len(expected), completion_ms=[row[1] for row in expected],
                deadline_rejections=sum(not ok for _, _, ok in expected), eof_cases=4,
                point_and_dex_stand_ins=True, network_calls=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
