"""PIP-461. Staged public scanner call sites. Parse source only, never import it."""
import ast
from hashlib import sha256
import json
from pathlib import Path


# Verified byte-identical to live33/operator/staged on this 33-module boundary.
ARCHIVE = Path(__file__).resolve().parents[4] / "progress50/steps/screen/before"
MANIFEST = "ef7166d238cc8a8906e3bbeefffb31622f24cc81243d86958fc82f78a9f3051a"
PINS = {
    "data/market_checks": "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107",
    "data/entry_quotes": "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
    "data/route_preview": "efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b",
    "data/migration": "fda17e49f6c5e224151e967cc180f585bc17a48fa2fafe5dd7473cd92d8b15a9",
    "core/pipeline": "0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687",
    "data/creator": "53268d07fd61e51f15ef632a4fa7ac0a5cc05f4f93df5983847ec707d3188438",
}
# Explicit public scanner review boundary. Never traverse the installation or private modules.
REVIEW = set(PINS) | {"data/" + x for x in (
    "cost_preview direct_pools discovery evidence feeds flow_continuity free_limit "
    "gecko_window issuer_status jupiter_leads launch_origin public_context public_links "
    "rpc spot_public spot_teams volume_history volume_windows"
).split()} | {"core/" + x for x in (
    "evidence_status followups health market_history opportunities spot_research supervisor "
    "voting_engine workers"
).split()}


def read():
    raw = {m: (ARCHIVE / (m + ".py")).read_bytes() for m in sorted(REVIEW)}
    hashes = {m: sha256(data).hexdigest() for m, data in raw.items()}
    assert all(hashes[m] == pin for m, pin in PINS.items())
    assert sha256("".join(k + v for k, v in hashes.items()).encode()).hexdigest() == MANIFEST
    return {m: ast.parse(data, filename=m) for m, data in raw.items()}


def at(tree, kind, line):
    node, = (n for n in ast.walk(tree) if isinstance(n, kind) and n.lineno == line)
    return node


def sites(module, tree):
    names = {"_request"} if module == "data/market_checks" else set()
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and n.module in ("data.market_checks", "market_checks"):
            assert not any(a.name == "*" for a in n.names)
            names.update(a.asname or a.name for a in n.names if a.name == "_request")
        # Flag any new module-qualified reference for manual review.
        assert not (isinstance(n, ast.Attribute) and n.attr == "_request"), (module, n.lineno)
    loads = [n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id in names
             and isinstance(n.ctx, ast.Load)]
    found = []
    for fn in (n for n in tree.body if isinstance(n, ast.AsyncFunctionDef)):
        for n in ast.walk(fn):
            if not isinstance(n, ast.Await) or not isinstance(n.value, ast.Call):
                continue
            call = n.value
            if call.func not in loads:
                continue
            ttl, = (ast.literal_eval(k.value) for k in call.keywords if k.arg == "ttl")
            method = ast.literal_eval(call.args[1])
            target = call.args[2]
            if isinstance(target, ast.Name):
                endpoint = {"QUOTE": "order", "PRICE": "price", "endpoint": "build"}[target.id]
            else:
                assert isinstance(target, ast.BoolOp) and target.values[-1].id == "SOLANA"
                endpoint = "rpc"
            found.append((module, n.lineno, fn.name, method, endpoint, ttl))
    assert len(found) == len(loads), (module, "untraced helper reference")
    return found


def check():
    modules = read()
    calls = sorted(site for m, tree in modules.items() for site in sites(m, tree))
    assert calls == [
        ("data/entry_quotes", 268, "_leg", "GET", "build", 8),
        ("data/entry_quotes", 301, "_leg", "GET", "order", 8),
        ("data/market_checks", 117, "verify_mints", "POST", "rpc", 30),
        ("data/market_checks", 155, "usd_quotes", "GET", "price", 60),
        ("data/market_checks", 173, "_leg", "GET", "order", 15),
        ("data/migration", 90, "_snapshot", "POST", "rpc", 30),
    ]
    market, entry = modules["data/market_checks"], modules["data/entry_quotes"]
    assert at(modules["data/creator"], ast.AsyncFunctionDef, 802).name == "_request"
    assert ast.unparse(at(entry, ast.Assign, 256).value) == "route_preview.BUILD if preview_point else QUOTE"
    preview = at(entry, ast.If, 263)
    assert ast.unparse(preview.test) == "preview_point" and preview.end_lineno == 274
    assert ast.literal_eval(at(modules["data/route_preview"], ast.Assign, 24).value).endswith("/build")
    assert ast.literal_eval(at(market, ast.Assign, 28).value).endswith("/order")
    assert ast.literal_eval(at(market, ast.Assign, 27).value).endswith("/price/v3")
    pipeline = modules["core/pipeline"]
    screen = at(pipeline, ast.Await, 1013).value
    assert screen.func.id == "screen" and ast.literal_eval(screen.args[4]) is True
    assert ast.unparse(at(market, ast.If, 226).test) == "viable and (not wallet_active) and (not plan_quotes)"
    assert at(market, ast.Await, 230).value.func.id == "round_trip"
    quote_calls = [at(pipeline, ast.Await, line).value for line in (521, 527, 528)]
    assert all(n.func.id == "enrich_quotes" for n in quote_calls)
    assert [[k.arg for k in n.keywords] for n in quote_calls] == [
        ["preview", "usdc"], ["narrow_bridge"], []]
    assert ast.literal_eval(quote_calls[0].keywords[0].value) is True
    req = at(market, ast.AsyncFunctionDef, 55)
    assert at(req, ast.If, 78).end_lineno < at(req, ast.AsyncFor, 84).lineno
    assert not any(isinstance(n, ast.Attribute) and n.attr in {"time", "monotonic", "headers"}
                   and n.lineno >= 84 for n in ast.walk(req))
    assert "Decimal if url == QUOTE else float" in ast.unparse(at(req, ast.Assign, 90))
    return dict(market_pin=PINS["data/market_checks"], public_modules=len(REVIEW), sites=calls,
                order_only_ttls=[8, 15], watch_plan_quotes=True, end_of_body_guard=False,
                unrelated_creator_helper=True, network_calls=0)


if __name__ == "__main__":
    print(json.dumps(check(), separators=(",", ":")))
