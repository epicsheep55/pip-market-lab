"""Offline query and response shape witnesses, with artificial string labels only."""
import ast
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
from types import SimpleNamespace as Row


FIXED = Path(__file__).resolve().parents[3]
TRIAL = FIXED / "operator/trial02"
API = "https://api.jup.ag/swap/v2/"
VENUES = "Raydium,Raydium CLMM,Raydium CP,Pump.fun Amm"
USDC, WSOL, MINT, POINT = "test-base", "test-bridge", "test-token", "test-point"


def source(path, prefix):
    text = path.read_bytes()
    assert sha256(text).hexdigest().startswith(prefix)
    return ast.parse(text)


def value(tree, name):
    expr, = [n.value for n in tree.body if isinstance(n, ast.Assign)
             and isinstance(n.targets[0], ast.Name) and n.targets[0].id == name]
    return expr


def extract(tree, *names, **env):
    body = [n for n in tree.body if type(n) is ast.FunctionDef and n.name in names]
    assert len(body) == len(names)
    exec(compile(ast.Module(body=body, type_ignores=[]), "isolated shapes", "exec"), env)
    return tuple(env[k] for k in names)


def matches(verb, path, items, body, *, target, expected):
    """Example strict check on a decoded multi-item fixture. Never sends anything."""
    return (type(verb) is str and verb == "GET" and type(path) is str and path == target
            and type(body) is bytes and body == b"" and type(items) is list
            and all(type(pair) is tuple and len(pair) == 2
                    and all(type(v) is str for v in pair) for pair in items)
            and len(items) == len(expected) and dict(items) == expected)


def suspect_order_field(node):
    """Extra defensive witness for the inert examples, not a production schema."""
    if type(node) is list:
        return any(suspect_order_field(v) for v in node)
    if type(node) is dict:
        for k, v in node.items():
            if type(k) is not str:
                return True
            if k.lower().endswith(("transaction", "instruction", "instructions")) and v not in (None, ""):
                return True
            if suspect_order_field(v):
                return True
    return False


def verify():
    order = source(FIXED / "routing/control/dispatcher.py", "0cf3d80ac1f59472")
    quotes = source(TRIAL / "data/entry_quotes.py", "08cef5231b4fbbde")
    build = source(TRIAL / "data/route_preview.py", "efb59ee8a97730fb")
    http = source(TRIAL / "data/market_checks.py", "3112a83f42c7d31e")
    routes = source(TRIAL / "live/routes.py", "28ee43737ecb5b31")
    assert ast.literal_eval(value(http, "QUOTE")) == API + "order"
    assert ast.literal_eval(value(build, "BUILD")) == API + "build"
    assert ast.literal_eval(value(http, "_LIMIT")) == 196608
    exclusion = ast.literal_eval(value(quotes, "_EXCLUDE"))
    assert sha256(exclusion.encode("ascii")).hexdigest() == (
        "4551dc18d26f16961774ae6ee3719a82c25942bb850a38e5b9d04d11f736aa28")
    venues = ",".join(ast.literal_eval(value(routes, "DEX_PROGRAM")))
    assert venues == VENUES
    assert ast.literal_eval(value(quotes, "_SLIP")) == 74
    assert ast.literal_eval(value(build, "SLIP")) == 75
    helper = dict(USDC=USDC, WSOL=WSOL, Candidate=Row, Unavailable=ValueError,
                  MAX_SLIPPAGE_PCT=1, Decimal=Decimal, localcontext=localcontext, re=re)
    raw, impact, route = extract(quotes, "_raw", "_impact", "_route",
                                _DEXES={"pumpswap": ("Pump.fun Amm",)}, **helper)
    order_params, order_measure = extract(
        order, "_order_params", "_order_measure", _EXCLUDE=exclusion, _SLIP=74,
        _RAYDIUM=ast.literal_eval(value(quotes, "_RAYDIUM")), USDC=USDC, WSOL=WSOL,
        Unavailable=ValueError, _raw=raw, _route=route, _impact=impact)
    fields = ast.literal_eval(value(routes, "_BUILD_FIELDS").args[0])
    _, parse = extract(routes, "_require", "parse_build", Route=Row, TOKEN_PROGRAM="test-program",
                       _BUILD_FIELDS=fields, struct=struct)
    decoder_calls = []
    def observed_decode(*args, **kwargs):
        decoder_calls.append(1)
        return parse(*args, **kwargs)

    build_params, measure = extract(build, "params", "measure", DEXES=venues, SLIP=75,
                                    parse_build=observed_decode, **helper)
    valid = refused = 0
    for quote in (USDC, WSOL):
        candidate = Row(dex_id="pumpswap", quote_mint=quote, mint=MINT)
        for src, dst, qty in ((USDC, MINT, 750000), (MINT, USDC, 9926)):
            base = dict(inputMint=src, outputMint=dst, amount=str(qty))
            suffix = (",Raydium,Raydium CLMM,Raydium CP" if quote == USDC else
                      ",Raydium CP" if src == USDC else ",Raydium CLMM,Raydium CP")
            specs = (
                ("order", order_params(candidate, src, dst, qty),
                 dict(**base, slippageBps="74", excludeRouters="jupiterz,dflow,okx",
                      excludeDexes=exclusion + suffix)),
                ("build", build_params(POINT, src, dst, qty),
                 dict(**base, slippageBps="75", taker=POINT, maxAccounts="36",
                      dynamicSwap="false", transactionVersion="0", wrapAndUnwrapSol="false",
                      dexes=VENUES)))
            for method, actual, expected in specs:
                target, pairs = API + method, list(actual.items())
                check = lambda p=pairs, v="GET", u=target, b=b"": matches(
                    v, u, p, b, target=target, expected=expected)
                assert check()
                valid += 1
                invalid = [check(v="POST"), check(u=API + "other"), check(u=target + "?a"),
                           check(b=b"x"), check(pairs + [pairs[0]]), check(pairs[1:]),
                           check(pairs + [("receiver", "extra")])]
                for key in expected:
                    invalid.append(check(list((actual | {key: "wrong"}).items())))
                assert not any(invalid)
                refused += len(invalid)

    # Exercise the real direct Order route accounting and impact parser. All
    # labels are fake and only the name of an extra field is under test.
    candidate = Row(mint=MINT, pair="test-pool", dex_id="pumpswap", quote_mint=USDC,
                    token_program="test-program")
    hop = dict(inputMint=USDC, outputMint=MINT, inAmount="750000", outAmount="10000",
               ammKey=candidate.pair, label="Pump.fun Amm")
    data = dict(router="metis", swapMode="ExactIn", inputMint=USDC, outputMint=MINT,
                inAmount="750000", outAmount="10000", otherAmountThreshold="9926", slippageBps=74,
                routePlan=[dict(bps=10000, swapInfo=hop)], priceImpactPct="0")
    assert order_measure(candidate, data, USDC, MINT, 750000) == (9926, 0)
    assert not suspect_order_field(data)
    blocked = 0
    for key in ("transaction", "swapTransaction", "swapInstruction", "taker", "receiver", "payer"):
        try:
            order_measure(candidate, data | {key: "test"}, USDC, MINT, 750000)
        except ValueError as exc:
            assert str(exc) == "unexpected transaction or account"
            blocked += 1
    assert blocked == 6
    omitted = ("signedTransaction", "setupInstructions", "otherInstructions")
    for key in omitted:
        altered = data | {key: "test"}
        assert order_measure(candidate, altered, USDC, MINT, 750000) == (9926, 0)
        assert suspect_order_field(altered)
    hidden = {"extra": {"swapInstruction": "inert label"}}
    altered = data | {"routePlan": [dict(bps=10000, swapInfo=hop | hidden)]}
    assert order_measure(candidate, altered, USDC, MINT, 750000) == (9926, 0)
    assert suspect_order_field(altered)
    assert "swapInstruction" in fields and not fields.intersection(
        {"transaction", "swapTransaction", "signedTransaction", "taker", "receiver", "payer"})
    build_refused = 0
    for key in ("transaction", "swapTransaction", "taker", "receiver", "payer"):
        try:
            measure(data | {key: None}, POINT, candidate, USDC, MINT, 750000, usdc=1.)
        except ValueError as exc:
            assert str(exc) == "invalid route preview"
            build_refused += 1
    assert build_refused == 5
    assert not decoder_calls
    # The same unknown top-level envelope must reach the existing decoder,
    # whose first field check rejects it before any instruction processing.
    payload = {k: v for k, v in data.items() if k != "router"}
    payload.update(transactionVersion=0, slippageBps=75, otherAmountThreshold="9925")
    assert payload.keys() <= fields
    try:
        measure(payload | hidden, POINT, candidate, USDC, MINT, 750000, usdc=1.)
    except ValueError as exc:
        assert str(exc) == "unsupported or inconsistent route preview"
        assert str(exc.__cause__) == "Unsupported or inconsistent Jupiter route"
    else:
        raise AssertionError("a rejected Build envelope produced a measurement")
    assert decoder_calls == [1]
    return dict(valid_query_shapes=valid, negative_query_checks=refused,
                order_nonempty_rejected=blocked, build_null_fields_rejected=build_refused,
                unchecked_order_aliases=list(omitted), hidden_order_marker_missed=True,
                extra_defensive_checks=4, existing_build_decoder_refusals=len(decoder_calls),
                full_route_validation=False, requests=0)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
