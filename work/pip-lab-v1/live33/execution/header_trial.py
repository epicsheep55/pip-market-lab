"""Synthetic check from HTTP headers through public quote publication.

Only closed public parser text is used. A fixed injected object supplies all timing and
bytes. No actual stream, clock, event loop, app import, network tool or endpoint exists.
"""
from __future__ import annotations
import ast
from copy import deepcopy
from decimal import Decimal, localcontext
from difflib import unified_diff
from email.utils import formatdate, parsedate_to_datetime
from functools import lru_cache
import json
from pathlib import Path
import re
import runpy
from types import SimpleNamespace as NS

HERE = Path(__file__).resolve().parent
R = runpy.run_path(str(HERE / "route.py"))
SOURCES, F, P = R["SOURCES"], R["F"], R["P"]
Hold = P["Hold"]
T = 1700000000


def repaired(value, is_order):
    return type(value) is str and (
        (value.isascii() and value.lower() == "identity") if is_order else value == "identity")


def source():
    original = (SOURCES/"data/market_checks.py").read_text(encoding="utf-8")
    helper = ('def _identity_encoding(value, is_order):\n'
              '    return type(value) is str and (\n'
              '        (value.isascii() and value.lower() == "identity") if is_order else value == "identity")\n\n\n')
    key = 'r.headers.get("content-encoding", "identity") == "identity"'
    replacement = '_identity_encoding(r.headers.get("content-encoding", "identity"), url == QUOTE)'
    marker = "async def _request("
    assert original.count(key) == original.count(marker) == 1
    return original, original.replace(marker, helper+marker).replace(key, replacement)


def diff():
    return "".join(unified_diff(*(s.splitlines(keepends=True) for s in source()),
                 fromfile="before/data/market_checks.py", tofile="research/data/market_checks.py"))


def extract(text, symbols):
    nodes = []
    for node in ast.parse(text).body:
        key = node.targets[0].id if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name) else getattr(node,"name",None)
        if key in symbols:
            nodes.append(node)
    unit = ast.Module(nodes, [])
    assert len(nodes) == len(symbols) and all(not isinstance(node,(ast.Import,ast.ImportFrom)) for node in ast.walk(unit))
    return compile(unit, "<isolated public checks>", "exec")


@lru_cache
def sources(patched):
    market = {"_unique","_LIMIT","_request"}
    if patched:
        market.add("_identity_encoding")
    entry = {"_GAP","_LEG_SECONDS","_BATCH_SECONDS","_SLIP","_RAYDIUM","_DEXES","_EXCLUDE",
             "_BridgeMismatch","_raw","_impact","_route","_reject_split_detour","_leg","clear_quote","enrich_quotes"}
    return (extract(source()[int(patched)],market),
            extract((SOURCES/"data/entry_quotes.py").read_bytes(),entry))


class NullScope:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class Stub(NullScope):
    params, auth, headers = {}, None, {}

    def __init__(self, changes):
        self.t = 0
        self.requests = []
        self.changes = changes
        self.events = F["fixture"]()["events"][:2]

    def build_request(self, method, endpoint):
        assert (method, endpoint) == ("GET", "order")
        return NS(headers={})

    async def advance(self, seconds):
        self.t += seconds

    def stream(self, method, parsed, *, params, **kwargs):
        i = len(self.requests)
        assert i in (0,1) and method == "GET" and parsed.host == "api.jup.ag"
        assert kwargs["follow_redirects"] is False and kwargs["headers"]["Accept-Encoding"] == "identity"
        e = self.events[i]
        assert params["amount"] == str(e["raw"]) and params["slippageBps"] == "74"
        self.requests.append(e["phase"])
        content = e["body"]
        change = self.changes.get(i, {})
        headers = {"date":formatdate(T+int(self.t)-change.get("age_date",0),usegmt=True), **change.get("headers",{})}
        status = change.get("status",200)
        if "edit" in change:
            q = json.loads(content)
            q.update(change["edit"])
            content = F["wire"](q)
        stream = self
        class Response(NullScope):
            async def aiter_bytes(self,n):
                assert n == 16384
                stream.t += change.get("duration", .1)
                yield content
        response = Response()
        response.headers = headers
        response.status_code = status
        return response


def run(patched, changes):
    stub = Stub(changes)
    def url(value):
        assert value == "order"
        return NS(scheme="https", host="api.jup.ag", userinfo="", fragment="")
    def sync(coroutine):
        try:
            coroutine.send(None)
        except StopIteration as done:
            return done.value
        raise AssertionError("external wait")
    class Plan:
        amount, gas_usd = .50, .02
    class Error(Exception):
        pass
    env = dict(Decimal=Decimal, localcontext=localcontext, re=re, json=json,
               parsedate_to_datetime=parsedate_to_datetime, time=NS(time=lambda:T+stub.t,monotonic=lambda:stub.t),
               httpx=NS(URL=url, HTTPError=Error, InvalidURL=Error), QUOTE="order", _COOL={}, _PACING={},
               asyncio=NS(timeout=lambda _:NullScope(),sleep=stub.advance),
               _Pace=lambda:NS(due=0, next_alternate=0, lock=NullScope()),
               Unavailable=Hold, MAX_ENTRY=1, MAX_SLIPPAGE_PCT=1, USDC=P["USDC"], WSOL=P["SOL"],
               TOKEN_PROGRAM=object(), TOKEN_2022=object(), mint_address=P["address"], Plan=Plan,
               route_preview=NS(ImpactLimit=Error), _impact_text=lambda x:"over",
               replace=lambda v, **kw:NS(**{**vars(v),**kw}))
    for code in sources(patched):
        exec(code,env)
    c = R["fixture"]("buy","bridge")["c"]
    c.source, c.token_program = "live", ""
    # Start with an unrelated previous pair that all failure paths must clear.
    c.quote_full, c.entry_quote_raw, c.return_quote_raw, c.tokens_quote_raw = True, 1, 2, 3
    final = sync(env["enrich_quotes"](stub,c,Plan()))
    if final.quote_full:
        assert (final.entry_quote_raw,final.tokens_quote_raw,final.return_quote_raw) == (500000,992600,486374)
        assert final.quote_status == "verified" and len(stub.requests) == 2
    else:
        assert all(getattr(final,k) is None for k in ("entry_quote_raw","tokens_quote_raw","return_quote_raw","quote_at","exit_quote_at"))
    return final.quote_status,len(stub.requests),final.quote_full


def check():
    original = run(False,{})
    assert original == ("verified",2,True) == run(True,{})
    recovered = unchanged = adverse = 0
    for i in (0,1):
        for identity in ("Identity","IDENTITY","IdEnTiTy"):
            mixed = {"content-encoding":identity}
            case = {i:{"headers":mixed}}
            old, candidate = run(False,case),run(True,case)
            assert old == (("entry" if i==0 else "exit")+" stale or invalid response",i+1,False)
            assert candidate == original
            recovered += 1
            for reason in ({"age_date":12},{"status":429},{"status":403},{"status":400},
                           {"edit":{"inAmount":"11"}},{"edit":{"routePlan":[]}},
                           {"edit":{"otherAmountThreshold":"0"}},{"edit":{"router":"unknown"}}):
                cases = {i:{"headers":mixed,**reason}}
                assert not run(False,cases)[2] and not run(True,cases)[2]
                unchanged += 1
            # Isolate the downside of restoring a previously rejected header.
            # Its content is never treated as usable here. A separate guard would be required.
            cases = {i:{"headers":mixed,"age_date":7,"duration":2.0}}
            assert not run(False,cases)[2] and run(True,cases)[2]
            adverse += 1
    for enc in ("identity","gzip","br","identity, identity","identity ",""):
        for i in (0,1):
            case = {i:{"headers":{"content-encoding":enc}}}
            assert run(False,case) == run(True,case)
            unchanged += 1
    return dict(mixed_case_pairs_restored=recovered, unchanged=unchanged, admitted_after_header_expiry=adverse,
                compatibility_only=True, standalone_change_recommended=False, real_requests=0)


if __name__ == "__main__":
    print(json.dumps(check()))
