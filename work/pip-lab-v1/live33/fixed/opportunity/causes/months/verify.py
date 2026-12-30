"""Read-only staged mutation checks with no service imports, sockets or real records."""
from __future__ import annotations

import ast
from collections import defaultdict
from contextlib import nullcontext
from dataclasses import dataclass, replace
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from runpy import run_path
from types import SimpleNamespace as NS

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / "operator/trial03"
NOW = 1_000.
PARTS = {
    "core/models": "MAX_AGE Candidate",
    "agents/common": "fresh number",
    "agents/risk": "MIN_DEPTH MIN_AGE_MINUTES MIN_LOCKED MAX_TOP10 MAX_SINGLE rug_issues",
    "agents/proof": "MIGRATION_TTL migration_problem",
    "data/feeds": "MINT SPL SPL_2022 _num _map _rows _address _pool _concentration _contract_ok _audit",
    "data/market_checks": "_blocked verify_mints",
    "data/rpc": "_PUBLIC_KEY _TOKEN_PROGRAM _TIMEOUT _Rejected _check _amount _validate _fail cross_check",
    "data/migration": "enrich_migration",
    "core/pipeline": "_complete",
}


def load():
    # All imported dependencies and I/O are absent. Supply only local doubles below.
    # run_path removes its temporary module before callers invoke verify().
    ns = dict(__name__="__main__", dataclass=dataclass, replace=replace, math=math, re=re,
              defaultdict=defaultdict, time=NS(time=lambda: NOW), USDC="usd", WSOL="native")
    source = {n: (SOURCE / (n + ".py")).read_bytes() for n in PARTS}
    assert sha256(b"".join(source.values())).hexdigest() == "e7797a24cc6e1f1d6890d6e9223c7d35ddd912c2c03552d3c8689afd51fa27e7"
    for path, names in PARTS.items():
        tree = ast.parse(source[path])
        body = tree.body if path != "core/pipeline" else next(
            n.body for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Pipeline")
        take = [n for n in body if getattr(n, "name", "") in names.split()
                or isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in names.split()]
        assert len(take) == len(names.split())
        exec(compile(ast.Module(body=take, type_ignores=[]), path, "exec"), ns)
    return ns


def finish(coro):
    # No event loop is needed. An unexpected asynchronous boundary is a test failure.
    try:
        coro.send(None)
    except StopIteration as done:
        return done.value
    raise AssertionError("unexpected wait")


def mutations(ns):
    mint, pair = "A" * 32, "B" * 32
    raw = ns["Candidate"](mint, "TEST", 1., NOW, pair=pair, quote_mint="usd",
                          dex_id="pumpswap", age_minutes=10, liquidity_usd=25_000)
    token = dict(mintAuthority=None, freezeAuthority=None, isInitialized=True, supply=100)
    report = dict(mint=mint, tokenProgram=ns["SPL"], rugged=False, risks=[], score_normalised=35,
                  markets=[dict(pubkey=pair, mintA=mint, lp=dict(lpLockedPct=100, lpLockedUSD=1, lpUnlocked=0))],
                  topHolders=[dict(owner=ch * 32, pct=2) for ch in "CDEFGHJKLM"])
    def audit(t=token, **kwargs):
        return ns["_audit"](raw, dict(report, token=t, **kwargs), NOW)

    c = audit()
    assert not ns["rug_issues"](c, NOW)
    out = dict(clean=c, score_missing=audit(score_normalised=None), score_high=audit(score_normalised=36),
               authority_missing=audit({k: v for k, v in token.items() if k != "mintAuthority"}),
               authority_malformed=audit(dict(token, mintAuthority=False)),
               authority_present=audit(dict(token, mintAuthority="C"*32)),
               authority_conflict=audit(freezeAuthority="C"*32))
    assert out["score_missing"] == out["score_high"]
    assert out["authority_malformed"] == out["authority_present"]
    assert out["authority_missing"].mint_disabled is None and out["authority_conflict"].freeze_disabled is False

    class Unavailable(Exception):
        pass

    async def fail_request(*a, **kw):
        raise Unavailable("unavailable")

    async def gather(a, b):
        return await a, await b

    async def read(client, url, name, method):
        if client == "timeout":
            raise TimeoutError
        info = dict(token, supply="100", decimals=6)
        if client == "active":
            info["freezeAuthority"] = "C"*32
        if client == "malformed":
            info["freezeAuthority"] = ""
        account = dict(executable=False, owner=ns["SPL"],
            data=dict(parsed=dict(type="mint", info=info), program="spl-token"))
        holders = [dict(address=ch * 32, amount="1", decimals=6) for ch in "123456789ABCDEFGHJKL"]
        return 10, dict(getAccountInfo=account, getTokenSupply=dict(amount="100", decimals=6),
                        getTokenLargestAccounts=holders)[method]

    ns.update(os=NS(getenv=lambda *a: "fixture", urandom=bytes),
              asyncio=NS(timeout=nullcontext, gather=gather), _request=fail_request, Unavailable=Unavailable,
              httpx=NS(URL=lambda _: NS(scheme="https", host="dummy", userinfo="", fragment=""),
                       HTTPError=OSError, InvalidURL=ValueError), _read=read, SOLANA="dummy",
              mint_address=lambda s: bool(s), _PUMP=None, _pump_pool=lambda *a: (None, "other", 0),
              Pubkey=NS(from_string=lambda s: s.encode(), find_program_address=lambda *a: (None,)))
    checked, _, slot = finish(ns["verify_mints"](None, [c]))
    out["mint_missing"] = checked[0]
    assert slot is None and checked[0].contract_safe is False and checked[0].mint_check == "unavailable"
    out["mint_blocked"] = ns["_blocked"](c, "blocked mint")
    out["mint_mismatch"] = ns["_blocked"](c, "program mismatch")
    out["rpc_timeout"] = finish(ns["cross_check"]("timeout", c))
    out["rpc_malformed"] = finish(ns["cross_check"]("malformed", c))
    out["rpc_active"] = finish(ns["cross_check"]("active", c))
    assert out["rpc_timeout"].contract_safe is False and out["rpc_timeout"].freeze_disabled is True
    assert out["rpc_malformed"].contract_safe is False and out["rpc_malformed"].freeze_disabled is True
    assert out["rpc_active"].contract_safe is False and out["rpc_active"].freeze_disabled is False
    out["wrong_pool"] = finish(ns["enrich_migration"](None, c))
    out["outside"] = finish(ns["enrich_migration"](None, replace(c, dex_id="raydium")))
    assert out["wrong_pool"].migration_verified is False and out["outside"].migration_verified is None
    for key in ("clean", "score_missing"):
        v = finish(ns["_complete"](NS(watching=False), "timeout", out[key]))
        assert v.contract_safe is False and v.migration_verified is False
        assert bool(v.notes) == (key == "clean")  # only an initially clear candidate reached RPC
        out["merged_" + key] = v
    return out

def verify():
    ns = load()
    out = mutations(ns)
    mod = run_path(str(HERE.parent / "safety_causes.py"))
    diagnose, C, E, M, G = (mod[k] for k in ("diagnose", "Cause", "Evidence", "Mint", "Migration"))
    c = out["clean"]
    out.update(contract_unknown=replace(c, contract_safe=None), no_audit=replace(c, audit_at=None),
               low_depth=replace(c, liquidity_usd=24_999), high_owner=replace(c, largest_pct=11),
               ordered=replace(c, contract_safe=False, mint_disabled=None, freeze_disabled=False,
                               liquidity_usd=10, migration_verified=False))
    # Compare stage issue order, including only an exact False in the separate route guard.
    labels = {"contract flagged": C.CONTRACT_BLOCKED, "contract unknown": C.CONTRACT_UNKNOWN,
              "mint authority on": C.MINT_AUTH_BLOCKED, "mint unknown": C.MINT_AUTH_UNKNOWN,
              "freeze on": C.FREEZE_AUTH_BLOCKED, "missing/stale audit": C.AUDIT_MISSING,
              "pool depth $24,999 (minimum $25k)": C.DEPTH_LOW,
              "pool depth $10 (minimum $25k)": C.DEPTH_LOW,
              "largest wallet 11.00% (limit 10%)": C.LARGEST_HIGH}
    checks = {}
    for name, row in out.items():
        staged = ns["rug_issues"](row, NOW)
        wanted = tuple(labels[s] for s in staged)
        if row.migration_verified is False:
            wanted += (C.MIGRATION_REJECTED,)
        got = diagnose(row, NOW)
        assert got.issues == wanted and got.first == (wanted[0] if wanted else C.NONE), name
        checks[name] = got
    kinds = {
        E.CLEAR: "clean outside",
        E.MISSING: "no_audit contract_unknown authority_missing",
        E.ADVERSE: "wrong_pool low_depth high_owner",
        E.UNCERTAIN: "score_missing score_high authority_present authority_malformed authority_conflict "
                     "mint_blocked mint_mismatch rpc_timeout rpc_malformed rpc_active",
        E.MISSING | E.UNCERTAIN: "mint_missing",
        E.ADVERSE | E.UNCERTAIN: "merged_clean merged_score_missing",
        E.MISSING | E.ADVERSE | E.UNCERTAIN: "ordered",
    }
    assert set(checks) == set(" ".join(kinds.values()).split())
    for expected, names in kinds.items():
        for name in names.split():
            assert checks[name].evidence == expected, name
    assert checks["mint_missing"].mint == M.UNVERIFIED
    assert checks["mint_blocked"].mint == checks["mint_mismatch"].mint == M.BLOCKED
    assert checks["wrong_pool"].migration == G.REJECTED and checks["outside"].migration == G.UNKNOWN
    for status, expected in (("verified", M.VERIFIED), ("verified · restricted routes", M.VERIFIED),
                             ("verified extra", M.UNKNOWN), ("unverified", M.UNVERIFIED)):
        assert diagnose(replace(c, mint_check=status), NOW).mint == expected
    # A nominal True does not establish current, matching migration proof.
    valid = replace(c, migration_verified=True, migration_source="fixture", migration_at=NOW-90,
                    migration_mint=c.mint, migration_pool=c.pair)
    assert not ns["migration_problem"](valid, NOW)
    for invalid in (replace(valid, migration_at=NOW-91), replace(valid, migration_pool="other")):
        assert ns["migration_problem"](invalid, NOW) and diagnose(invalid, NOW).migration == G.VERIFIED
    assert diagnose(replace(c, migration_verified=0), NOW).migration == G.INVALID
    assert diagnose(c, False).first == C.CLOCK_INVALID and diagnose(None, NOW).first == C.UNAVAILABLE
    return dict(stage="trial03", issue_and_evidence_checks=len(checks), indistinguishable_pairs=2,
                migration_true_without_valid_proof=2, rpc_mutations=3, combined_checks=2)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
