"""Read-only test of pinned research dispatch code with synchronous inert stubs."""
from __future__ import annotations

import ast
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

BASE = Path(__file__).resolve().parent
PINS = "dc4d5e8f597650560578e0085c12c3506d3af3b6d9e8458936b23786f5c759d4"


class Unavailable(Exception):
    """Synthetic counterpart of the bridge's constant public error class."""


class Immediate:
    def __init__(self, seconds):
        assert seconds == 14

    async def __aenter__(self):
        return self

    async def __aexit__(self, *items):
        return False


def finish(coro):
    # All mocks return inline. No event loop, filesystem client or network.
    try:
        coro.send(None)
    except StopIteration as done:
        return done.value
    finally:
        coro.close()
    raise AssertionError("unexpected suspension")


def load_fragment():
    fragment = (BASE / "BridgeBaseline.txt").read_bytes()
    if hashlib.sha256(fragment).hexdigest() != PINS:
        raise AssertionError("unexpected bridge excerpt")
    raw = fragment
    body = ast.parse(raw).body
    nodes = [node for node in body if getattr(node, "name", "") in ("call", "error", "Bridge")]
    assert [n.name for n in nodes] == ["call", "error", "Bridge"]
    assert b"".join(raw.splitlines(keepends=True)[nodes[0].lineno - 1:nodes[-1].end_lineno]) == fragment
    assert [n.name for n in ast.parse(fragment).body] == ["call", "error", "Bridge"]
    return compile(fragment, "BridgeBaseline.txt", "exec", dont_inherit=True)


def verify():
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Use Python 3.12 without optimization")
    state, client = object(), object()
    expected = dict(healthy=False, recent_market_batch=False, jupiter_recent_quotes=False,
                    workers_with_recent_ballots=12)
    result = {"mint": "synthetic", "executed": False, "includes_wallet_fees": False}
    counts = {"health": 0, "quote": 0}
    cases = []

    def health(arg):
        assert arg is state
        counts["health"] += 1
        return expected.copy()

    async def trip(arg, mint):
        assert arg is client and mint == "synthetic"
        counts["quote"] += 1
        if isinstance(result, Exception):
            raise result
        return result.copy()

    env = dict(STATE=state, health=health, round_trip=trip, json=json, SUPPORTED=("offline",),
               NOTES=("pip_health", "pip_latest_votes", "gmgn_token_research", "jupiter_quote_check"),
               mint_address=lambda value: value == "synthetic", Unavailable=Unavailable,
               asyncio=SimpleNamespace(timeout=Immediate))
    exec(load_fragment(), env)
    server = env["Bridge"](client)

    def request(name, args, **extra):
        obj = {"jsonrpc": "2.0", "id": 47, "method": "tools/call",
               "params": {"name": name, "arguments": args, **extra}}
        reply = finish(server.reply(obj))
        assert reply["id"] == 47 and reply["jsonrpc"] == "2.0"
        return reply

    def get(name, args, failure=False):
        payload = request(name, args)["result"]
        assert payload["isError"] is failure and len(payload["content"]) == 1
        part = payload["content"][0]
        assert part["type"] == "text"
        return part["text"] if failure else json.loads(part["text"])

    def check_health():
        assert get("pip_health", {}) == expected

    quote, args = "jupiter_quote_check", {"mint": "synthetic"}
    assert request("pip_health", {})["error"]["code"] == -32002
    assert finish(server.reply({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                "params": {"protocolVersion": "offline"}}))["result"]
    assert finish(server.reply({"jsonrpc": "2.0", "method": "notifications/initialized"})) is None
    cases.append("handshake")
    assert finish(env["call"](client, "pip_health", {})) == expected
    check_health()
    cases.append("unhealthy-pass-through")
    assert get(quote, args) == result
    check_health()
    cases.append("independent-success")
    expected.update(healthy=True, recent_market_batch=True, jupiter_recent_quotes=True)
    check_health()
    result = Unavailable("on cooldown")
    assert get(quote, args, True) == "Public quote unavailable. on cooldown"
    check_health()
    cases.append("independent-refusal")

    pre = counts.copy()
    invalid = [("pip_health", {"mint": "synthetic"}), (quote, {}), (quote, {"mint": "invalid"}),
               (quote, {"mint": "synthetic", "amount": 1}), ("unlisted", {}), (quote, [])]
    for name, invalid_args in invalid:
        assert request(name, invalid_args)["error"]["code"] == -32602
    assert request(quote, args, extra=True)["error"]["code"] == -32602
    assert counts == pre
    cases.append("seven-bad-inputs")

    for exc in (TimeoutError("SYNTHETIC_DETAIL"), RuntimeError("SYNTHETIC_DETAIL")):
        result = exc
        assert get(quote, args, True) == "Research unavailable. No order attempted."
    check_health()
    cases.append("unexpected-errors-redacted")
    result = Unavailable("SYNTHETIC_DETAIL")
    assert get(quote, args, True) == "Public quote unavailable. SYNTHETIC_DETAIL"
    cases.append("public-error-text-is-trusted")
    result = {"synthetic": float("nan")}
    assert request(quote, args)["error"] == {"code": -32602, "message": "Unknown tool or invalid arguments"}
    check_health()
    cases.append("nonfinite-response-misclassified")
    assert counts == {"health": 7, "quote": 6}
    return {"cases": cases, "stub_calls": counts}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
