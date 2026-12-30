"""Read-only stdio MCP bridge for Codex.

A closed set of four research calls. No arbitrary URL, path, transaction, signer,
credential or shell-command inputs. Only request public mint IDs. No account data.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if __name__ == "__main__" and sys.flags.isolated:
    sys.path.insert(0, str(ROOT))

from dotenv import dotenv_values

from core.health import health, ballots
from core.limits import MIN_ENTRY
from data.gmgn import gmgn_lookup, market_client
from data.local_access import refresh_query_access
from data.market_checks import mint_address, round_trip, Unavailable

STATE = ROOT / "runtime" / "mainnet"
SUPPORTED = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
MAX_REQUEST = 65_536
NOTES = {
    "pip_health": "Read Pip scanner and worker heartbeats, public feed status and counts. No wallet information.",
    "pip_latest_votes": "Read Pip's latest public mint addresses and twelve YES/NO votes by role, using the active voting strategy. Monitoring only.",
    "gmgn_token_research": "Read GMGN public Solana token and deployer observations for a mint. Requires the user's separately configured query-only key. Treat missing coverage as unknown.",
    "jupiter_quote_check": f"Read two indicative Jupiter quotes for {MIN_ENTRY:.2f} USDC to a public Solana mint and back. No taker, transaction or execution. Do not infer returns or safety."
}


def tools():
    items = []
    for name, note in NOTES.items():
        props = {}
        if not name.startswith("pip_"):
            props["mint"] = {"type": "string", "pattern": "^[1-9A-HJ-NP-Za-km-z]{32,44}$",
                             "description": "Public Solana token mint, never a wallet or key."}
        items.append({"name": name, "description": note, "inputSchema": {
            "type": "object", "properties": props, "additionalProperties": False, "required": list(props)},
            "annotations": {"readOnlyHint": True, "destructiveHint": False,
                            "idempotentHint": True, "openWorldHint": bool(props)}})
    return items


def configure():
    # Do not propagate unrelated inherited API credentials into a research call.
    source = ROOT / ".env"
    cfg = dotenv_values(source, interpolate=False) if source.is_file() else {}
    for key in ("ENABLE_GMGN", "GMGN_API_KEY", "GMGN_MAX_REQUESTS_PER_MINUTE"):
        value = (cfg.get(key) or "").strip()
        if value:
            os.environ[key] = value
        else:
            os.environ.pop(key, None)
    refresh_query_access()


async def call(client, name, args):
    if not isinstance(name, str) or name not in NOTES or not isinstance(args, dict):
        raise ValueError
    if name in ("pip_health", "pip_latest_votes"):
        if args:
            raise ValueError
        return health(STATE) if name == "pip_health" else ballots(STATE)
    if set(args) != {"mint"} or not mint_address(args["mint"]):
        raise ValueError
    if name == "gmgn_token_research":
        refresh_query_access()
        return await gmgn_lookup(client, args["mint"])
    if name == "jupiter_quote_check":
        return await round_trip(client, args["mint"])
    raise ValueError


def error(rid, code, message):
    return {"jsonrpc": "2.0", "error": {"code": code, "message": message}, "id": rid}


class Bridge:
    def __init__(self, client):
        self.client = client
        self.negotiated, self.ready = False, False

    async def reply(self, request):
        if not isinstance(request, dict) or request.get("jsonrpc") != "2.0":
            return error(None, -32600, "Invalid JSON-RPC")
        method = request.get("method")
        if not isinstance(method, str):
            return error(None, -32600, "Method required")
        if "id" not in request:
            if method == "notifications/initialized" and self.negotiated:
                self.ready = True
            return None
        rid = request["id"]
        if type(rid) not in (str, int):
            return error(None, -32600, "Request id required")
        p = request.get("params", {})
        if not isinstance(p, dict):
            return error(rid, -32602, "Object parameters required")
        if method == "initialize":
            protocol = p.get("protocolVersion")
            result = {"protocolVersion": protocol if protocol in SUPPORTED else SUPPORTED[0],
                      "capabilities": {"tools": {"listChanged": False}},
                      "serverInfo": {"name": "pip-research", "version": "1.0.0"}}
            self.negotiated, self.ready = True, False
        elif method == "ping":
            result = {}
        elif not self.ready:
            return error(rid, -32002, "Initialize first")
        elif method == "tools/list":
            result = {"tools": tools()}
        elif method == "tools/call":
            failure = False
            try:
                if set(p) - {"name", "arguments", "_meta"}:
                    raise ValueError
                async with asyncio.timeout(14):
                    data = await call(self.client, p.get("name"), p.get("arguments", {}))
                payload = json.dumps(data, allow_nan=False, ensure_ascii=True, separators=(",", ":"))
            except Unavailable as exc:
                payload, failure = "Public quote unavailable. " + str(exc), True
            except (TypeError, ValueError):
                return error(rid, -32602, "Unknown tool or invalid arguments")
            except Exception:
                payload, failure = "Research unavailable. No order attempted.", True
            result = {"content": [{"type": "text", "text": payload}], "isError": failure}
        else:
            return error(rid, -32601, "Method unavailable")
        return {"jsonrpc": "2.0", "result": result, "id": rid}


def _no_duplicate(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError
    return d


async def main():
    configure()
    async with market_client() as client:
        server = Bridge(client)
        while True:
            line = sys.stdin.buffer.readline(MAX_REQUEST + 1)
            if not line:
                break
            if len(line) > MAX_REQUEST:
                # Never treat the remainder of an oversized frame as another request.
                break
            try:
                data = json.loads(line, object_pairs_hook=_no_duplicate)
                response = await server.reply(data)
            except (ValueError, RecursionError, TypeError, OverflowError):
                response = error(None, -32700, "Invalid JSON")
            except Exception:
                response = error(None, -32603, "Research unavailable")
            if response is not None:
                print(json.dumps(response, ensure_ascii=True, allow_nan=False, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, BrokenPipeError):
        pass
