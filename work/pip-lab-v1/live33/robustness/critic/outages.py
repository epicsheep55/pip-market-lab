"""PIP-463 synthetic-only RugCheck transport and decision diagnostics."""
from __future__ import annotations

import ast
from collections import defaultdict
from contextlib import nullcontext
from dataclasses import dataclass, replace
from email.utils import parsedate_to_datetime, formatdate
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from types import MethodType, SimpleNamespace as NS


SRC = Path(__file__).resolve().parents[5] / "outputs/crypto_consensus"
BASELINE = Path(__file__).resolve().parents[1] / "baseline/feeds.py"
ORIGINAL = "46861352a027baf4e3cc9ce306a3cdf8c3bccf65545288e64b8b97a51e8a1596"
HOST = "fixture.invalid"
MINT = "Ftoken001"
PAIR = "Fpool0001"
PROGRAM = "Fprogram1"
BASE = 1_700_000_000
WANTED = {
    "data/feeds.py": {"_fetch", "_inspect", "_report_mint", "_num", "_only_keys",
                      "_nonfinite", "_finite_float", "_decode_report", "_map", "_rows",
                      "_address", "_audit", "_contract_ok", "_pool", "_concentration"},
    "agents/risk.py": {"rug_guard", "rug_issues"},
    "agents/common.py": {"number", "fresh", "vote"},
    "agents/proof.py": {"recent_sale", "count"},
}


def require(ok, info):
    if not ok:
        raise AssertionError(info)


def original_feed():
    data = BASELINE.read_bytes()
    require(sha256(data).hexdigest()==ORIGINAL, "changed pre-recovery feed baseline")
    return data.decode("utf-8-sig")


def run_now(coro):
    # Every awaited dependency is immediate. Refuse actual waits or pending work.
    try:
        coro.send(None)
    except StopIteration as finished:
        return finished.value
    finally:
        coro.close()
    raise AssertionError("unexpected suspension")


@dataclass
class Candidate:
    mint: str = MINT
    pair: str = PAIR
    audit_at: float | None = None
    observed_at: float = BASE
    macro_at: float = BASE
    flow_at: float = BASE
    sale_at: float = BASE
    seller_wallets: int = 1
    dev_rugs: int = 0
    dev_dumps: int = 0
    liquidity_usd: int = 30000
    age_minutes: int = 30
    top10_pct: float | None = None
    largest_pct: float | None = None
    lp_locked_pct: float | None = None
    mint_disabled: bool | None = None
    freeze_disabled: bool | None = None
    contract_safe: bool | None = None
    creator: str = ""
    token_program: str = ""
    notes: tuple = ()


class Clock:
    elapsed = 0

    def time(self):
        return BASE + self.elapsed

    def monotonic(self):
        return 100 + self.elapsed


class Reply:
    def __init__(self, status=200, data=None, headers=None):
        self.status_code = status
        self.headers = headers or {}
        self.body = data if isinstance(data, bytes) else json.dumps(data).encode("ascii")

    async def aiter_bytes(self, size):
        yield self.body


class Fake:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.calls = 0

    def stream(self, method, url, **opts):
        require(method == "GET" and url == f"https://{HOST}/v1/tokens/{MINT}/report" and not opts,
                "unexpected transport")
        self.calls += 1
        r = next(self.replies)
        if isinstance(r, Exception):
            raise r
        return nullcontext(r)


def complete():
    return dict(mint=MINT, tokenProgram=PROGRAM, rugged=False, creator="Fcreator1", risks=[],
                score_normalised=5, token=dict(isInitialized=True, supply=1000,
                                              mintAuthority=None, freezeAuthority=None),
                markets=[dict(pubkey=PAIR, mintA=MINT, lp=dict(lpLockedPct=100,
                                                               lpLockedUSD=100, lpUnlocked=0))],
                topHolders=[dict(owner=f"Fowner{i:03}", pct=2) for i in range(10)])


async def enrich(client, candidate, data, pair, pending):
    return candidate


def extract():
    ns = dict(asyncio=NS(timeout=lambda seconds: nullcontext()),
              httpx=NS(URL=lambda url: NS(host=HOST), HTTPError=type("FakeHTTPError",(Exception,),{})),
              prefetch_tape=lambda *args: nullcontext(), enrich=enrich, replace=replace,
              parsedate_to_datetime=parsedate_to_datetime, json=json, math=math, re=re,
              defaultdict=defaultdict, MINT=re.compile("F[a-z0-9]{8}"), SPL=PROGRAM,
              SPL_2022="Fprogram2", mint_address=lambda x: x==MINT, RUG=f"https://{HOST}/v1/tokens")
    constants = {"MIN_DEPTH", "MIN_AGE_MINUTES", "MIN_LOCKED", "MAX_TOP10", "MAX_SINGLE",
                 "MAX_AGE", "_DEFAULT_RESPONSE_BYTES", "_FULL_REPORT_BYTES"}
    # The extracted _fetch default argument needs MAX_AGE at definition time.
    for file, names in {"core/models.py":set(), **WANTED}.items():
        source = original_feed() if file=="data/feeds.py" else (SRC / file).read_text(encoding="utf-8-sig")
        tree = ast.parse(source)
        nodes = []
        for item in tree.body:
            if isinstance(item, ast.Assign) and len(item.targets)==1:
                name = getattr(item.targets[0],"id",None)
                if name in constants:
                    ns[name] = ast.literal_eval(item.value)
            scope = item.body if isinstance(item, ast.ClassDef) and item.name=="MarketFeeds" else (item,)
            for fn in scope:
                if isinstance(fn, (ast.FunctionDef,ast.AsyncFunctionDef)) and fn.name in names:
                    require(not fn.decorator_list, ("decorator", fn.name))
                    nodes.append(fn)
        require({n.name for n in nodes} == names, ("missing source", file))
        exec(compile(ast.Module(body=nodes, type_ignores=[]), file, "exec"), ns)
    require(constants <= ns.keys(), "missing source constants")
    return ns


class Fixture:
    def __init__(self, template, replies):
        self.clock = Clock()
        self.client = Fake(replies)
        self.cooldown = {}
        self.ns = template
        self.ns["time"] = self.clock
        self._fetch = MethodType(template["_fetch"], self)

    def inspect(self, at=0):
        self.clock.elapsed = at
        now = self.clock.time()
        seed = Candidate(observed_at=now, macro_at=now, flow_at=now, sale_at=now)
        c = run_now(self.ns["_inspect"](self, seed))
        vote = run_now(self.ns["rug_guard"](NS(token=c, now=now)))
        return dict(note=c.notes[0] if c.notes else "", audit=c.audit_at is not None,
                    vote=vote["vote"], confidence=vote["confidence"],
                    flagged="contract flagged" in vote["reason"])


def run():
    ns = extract()
    results = {}
    passed = dict(note="", audit=True, vote="YES", confidence=85, flagged=False)
    for code, header, wait in ((429,"7",7), (418,"11",11), (429,None,60), (418,None,86400),
                               (429,"0",60), (429,"broken",60), (429,"1e17",60),
                               (429,formatdate(BASE+180, usegmt=True),60), (429,"1",1)):
        f = Fixture(ns, [Reply(code, headers={} if header is None else {"retry-after":header}),
                         Reply(data=complete())])
        first = f.inspect()
        require(first == dict(note=f"RugCheck: HTTP {code}", audit=False, vote="NO",
                              confidence=0, flagged=False), ("first refusal", code, header, first))
        require(f.cooldown == {HOST:100+wait}, ("deadline", header))
        prior = f.inspect(wait-.01)
        require(prior == {**first,"note":"RugCheck: cooldown"} and f.client.calls == 1,
                ("suppression", header))
        require(f.inspect(wait) == passed and f.client.calls == 2, ("recovery", header))
        results[f"{code}|{header or 'missing'}"] = wait
    retry = {}
    for label, reply, problem in (
            ("bad_json",Reply(data=b"{"),"invalid report"),
            ("wrong_mint",Reply(data={"mint":"Fwrong001"}),"invalid report"),
            ("timeout",TimeoutError(),"TimeoutError"),
            ("server",Reply(503),"HTTP 503"),
            ("stale",Reply(data=complete(),headers={"age":"601"}),"stale"),
            ("mint_only",Reply(data={"mint":MINT}),""),
            ("explicit_risk",Reply(data={**complete(),"rugged":True}),"")):
        f = Fixture(ns,[reply,Reply(data=complete())])
        result = f.inspect()
        expected = (dict(note=f"RugCheck: {problem}", audit=False, vote="NO", confidence=0, flagged=False)
                    if problem else dict(note="", audit=True, vote="NO", confidence=98, flagged=True))
        require(result == expected and not f.cooldown and f.client.calls == 1, (label,result))
        require(f.inspect() == passed and f.client.calls == 2, ("second inspection",label))
        retry[label] = result
    return dict(cooldown_seconds=results, recovered_at_deadline=len(results),
                repeated_inspection=retry, immediate_recoveries=len(retry))


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
