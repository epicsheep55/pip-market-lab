"""PIP-394. Audit the synchronous boundary by parsing pinned files only."""
import ast
import json
from hashlib import sha256
from pathlib import Path

SCREEN = Path(__file__).resolve().parents[3] / "steps/screen"
PINS = {
    "before": {
        "data/entry_quotes.py": "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
        "data/market_checks.py": "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107",
    },
    "strict": {
        "data/entry_quotes.py": "b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496",
        "data/market_checks.py": "c011c57e01d52075f7c1c55033015cfb5664b20c586e23f599b4cc20f85e603b",
    },
}
COMMON = {
    "agents/proof.py": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    "core/models.py": "b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a",
}


def read(version, name):
    raw = (SCREEN / version / name).read_bytes()
    assert sha256(raw).hexdigest() == (PINS[version] | COMMON)[name]
    return ast.parse(raw)


def named(tree, name):
    node, = [n for n in tree.body if getattr(n, "name", None) == name]
    return node


def literal(tree, name):
    node, = [n for n in tree.body if isinstance(n, ast.Assign) and
             getattr(n.targets[0], "id", None) == name]
    return ast.literal_eval(node.value)


def span(nodes):
    return [nodes[0].lineno, nodes[-1].end_lineno]


def no_io(nodes):
    banned = {"_request", "client", "time", "asyncio", "_leg", "enrich_quotes",
              "httpx", "route_preview", "pace", "deadline", "_COOL", "_PACING",
              "exec", "eval", "open", "__import__"}
    for top in nodes:
        for n in ast.walk(top):
            assert not isinstance(n, (ast.AsyncFunctionDef, ast.AsyncWith, ast.AsyncFor, ast.Await,
                                      ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal,
                                      ast.Yield, ast.YieldFrom))
            if isinstance(n, ast.Name):
                assert n.id not in banned
            if isinstance(n, ast.Attribute):
                assert not n.attr.startswith("__")


def trace(version):
    strict = version == "strict"
    market = read(version, "data/market_checks.py")
    entry = read(version, "data/entry_quotes.py")
    proof = read(version, "agents/proof.py")
    assert literal(read(version, "core/models.py"), "MAX_SLIPPAGE_PCT") == 1
    assert literal(market, "_LIMIT") == 196608 and literal(entry, "_SLIP") == 74
    assert literal(market, "QUOTE").endswith("/swap/v2/order")
    helpers = [named(market, "_unique")]
    if strict:
        helpers += [named(market, "_order_constant"), named(market, "_order_decimal")]
    helpers += [named(entry, n) for n in ("_raw", "_impact", "_reject_split_detour", "_route")]
    if strict:
        helpers.append(named(entry, "_screen_metadata"))
    helpers.append(named(proof, "impact_text"))
    assert all(type(n) is ast.FunctionDef and not n.decorator_list for n in helpers)

    # Only the exact /order branch of buffered JSON parsing, never the stream.
    request = named(market, "_request")
    branch, root, done = request.body[0].body[-3:]
    if strict:
        assert ast.unparse(branch.test) == "url == QUOTE"
        decode, = branch.body
        assert isinstance(decode, ast.With) and ast.unparse(decode.items[0].context_expr) == "localcontext()"
        load = decode.body[0].value
        assert {x.arg: ast.unparse(x.value) for x in load.keywords} == {
            "object_pairs_hook": "_unique", "parse_constant": "_order_constant", "parse_float": "_order_decimal"}
    else:
        decode = branch
        load = decode.value
        assert {x.arg: ast.unparse(x.value) for x in load.keywords} == {
            "object_pairs_hook": "_unique", "parse_float": "Decimal if url == QUOTE else float"}
    assert ast.unparse(load.func) == "json.loads" and ast.unparse(load.args[0]) == "body"
    assert ast.unparse(root.test) == "not isinstance(data, dict)" and ast.unparse(done) == "return data"
    assert span([decode, root, done]) == ([102, 109] if strict else [90, 94])

    # Locate the one /order read, then discard it and the entire retry mechanism.
    body = named(entry, "_leg").body
    pos, = [i for i, n in enumerate(body) if isinstance(n, ast.Assign)
            and isinstance(n.value, ast.Await) and ast.unparse(n.value.value.func) == "_request"]
    assert ast.unparse(body[pos].value.value.args[2]) == "QUOTE"
    pre = body[pos+1:pos+9]
    assert span(pre) == ([376, 393] if strict else [305, 322])
    assert [type(x).__name__ for x in pre] == ["If", "If", "If", "Assign", "Assign", "Assign", "If", "Assign"]
    assert ast.unparse(pre[-1]) == "impact = _impact(data)"
    assert "0 <= bps <= 75" in ast.unparse(pre[-2])
    route_try = body[pos+9]
    route, = route_try.body
    assert ast.unparse(route) == "_route(c, data, src, dst, raw, out)"
    assert route.lineno == (395 if strict else 324)
    handler, = route_try.handlers
    assert ast.unparse(handler.type) == "_BridgeMismatch"
    extras = []
    if strict:
        rejected, accepted = handler.body[0], body[pos+10]
        assert ast.unparse(rejected) == "_screen_metadata(data, src, dst, raw, out, {})"
        assert ast.unparse(accepted) == "_screen_metadata(data, src, dst, raw, out, labels if labels is not None else {})"
        assert (rejected.lineno, accepted.lineno) == (398, 427)
        extras = [rejected, accepted]
    assert ast.unparse(body[-1]) == "return (at, minimum, impact)"
    no_io(helpers + [decode, root, done] + pre + [route] + extras)

    pair = ast.unparse(named(entry, "enrich_quotes"))
    assert pair.index("if impact > MAX_SLIPPAGE_PCT:") < pair.index("back_at, back, reverse_impact = await _leg")
    assert "c.mint, USDC, tokens" in pair and "impact_pct=max(impact, reverse_impact)" in pair
    assert "if not at <= back_at <= now <= at + 12:" in pair
    assert "if c.impact_pct > MAX_SLIPPAGE_PCT:" in ast.unparse(named(proof, "route_risk"))
    info = dict(decode_lines=span([decode]), object_check_and_return=span([root, done]),
                leg_prefix=span(pre), route_call=route.lineno,
                rejected_metadata=extras[0].lineno if extras else None,
                accepted_metadata=extras[1].lineno if extras else None,
                helper_lines={x.name: span([x]) for x in helpers})
    fingerprints = {x.name: ast.dump(x) for x in helpers}
    fingerprints["leg_prefix_and_route"] = tuple(ast.dump(x) for x in pre+[route])
    return info, fingerprints


def check():
    before, old = trace("before")
    strict, new = trace("strict")
    assert set(new) - set(old) == {"_order_constant", "_order_decimal", "_screen_metadata"}
    assert {key for key in old if old[key] != new[key]} == {"_impact"}
    return dict(before=before, strict=strict, file_version_pins=8,
                identical_prefix_statements=8, request_calls=0, application_imports=0,
                order="Bound bytes to 196608. Preserve duplicate rejection and Decimal parsing. Strict selects only the localcontext branch. Before must bind url == QUOTE. Require an object and hold malformed input.",
                inputs="Use independent candidate, exact directions, requested integer units and canonical public mint and pool checks. Supply _DEXES, _RAYDIUM, USDC, WSOL, approved exception types and impact formatter.",
                route="Apply the eight statements then the single route call. On classified mismatch strict checks disposable metadata only and still rejects. Never run retry or alternate selection. On success strict uses one fresh map shared solely by this pair.",
                risk="Require both absolute impacts at most 1% separately. Quote completion can precede a resale impact veto. Sale input equals purchase minimum. Do not invent a sale after a rejected buy.",
                limits="No HTTP status, headers, acquisition times, retry permissions, freshness, approval, costs or fills follow from bytes. The decoder and predicates were inspected statically. No replay ran.")


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
