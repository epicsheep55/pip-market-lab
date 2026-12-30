"""Synthetic shortlist challenge. Python 3.12 -B -I -S, no application imports."""
from __future__ import annotations
import ast
from dataclasses import asdict, dataclass, replace
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path
import re
from types import SimpleNamespace

FIXED = Path(__file__).resolve().parents[3]
STAGE = FIXED / "operator/trial03"
NOW = 10_000


def isolated():
    raw = (FIXED / "operator/trial03.json").read_bytes()
    assert sha256(raw).hexdigest() == "0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6"
    hashes = json.loads(raw)
    # Local symbolic identities and a frozen clock. Use no wallet, signer, RPC or program library.
    g = dict(__name__="__main__", time=SimpleNamespace(time=lambda: NOW), dataclass=dataclass,
             Decimal=Decimal, localcontext=localcontext, re=re, SKIP=set(), USDC="U", WSOL="S",
             mint_address=lambda s: bool(s), canonical_pump_address=lambda c: False)
    names = {
        "core/models.py": "ROLE_NAMES AGENTS APPROVALS MAX_AGE MAX_SLIPPAGE_PCT Candidate",
        "agents/common.py": "number fresh",
        "agents/proof.py": "count",
        "agents/market.py": "turnover_multiple ENTRY_READY entry_signal",
        "agents/risk.py": "MAX_SINGLE MAX_TOP10 MIN_LOCKED MIN_AGE_MINUTES MIN_DEPTH rug_issues",
        "agents/strength.py": "ORIGINAL MARKET",
        "data/issuer_status.py": """OFF_CURVE PUMP_SHARING PUBLIC_SIGNATURES PUBLIC_DETAILS
            DEEP_SIGNATURE_LIMIT DEEP_DETAIL_LIMIT SIGNER_LIMITS""",
        "data/review_memory.py": """HARD_SECONDS SOFT_SECONDS CREATOR_SECONDS OFF_BAND_SECONDS
            ROUTE_SECONDS LOOKBACK _WEAK _CHART_NO _HOLD _CREATOR_ISSUES _UNSUPPORTED _IMPACT
            _BRIDGE_IMPACT _same_market _outside_band directional_counts measured_surge _flow_shortfall
            _weak_creator LastReview _repeat_issue _reason remember""",
        "data/feeds.py": """_count _rank _watch_snapshot _active_total _active_pool _entry_hint
            _directional _flow_lead _warming_lead _flow_size _trade_room _cost_hint _rotate
            _shortlist fee_room _lower_cost_pump""",
    }
    for file, symbols in names.items():
        data = (STAGE / file).read_bytes()
        assert sha256(data).hexdigest() == hashes[file]
        nodes = []
        for x in ast.parse(data.decode("utf-8-sig")).body:
            if isinstance(x, (ast.FunctionDef, ast.ClassDef)):
                name = x.name
            elif isinstance(x, ast.Assign):
                name = ast.unparse(x.targets[0])
            else:
                continue
            if name in symbols.split():
                nodes.append(x)
        exec(compile(ast.Module(body=nodes,type_ignores=[]),file,"exec"), g)
        assert set(symbols.split()) <= g.keys()
    return SimpleNamespace(**g)


def verify():
    if not __debug__:
        raise RuntimeError("Assertions required")
    s = isolated()
    def make(i, **kw):
        base = s.Candidate(f"m{i}","test",100.,NOW,pair=f"p{i}",dex_id="raydium",quote_mint="U",
                           volume_5m=3000,volume_1h=24_000,age_minutes=45,liquidity_usd=50_000,
                           buys_5m=12,sells_5m=8,change_5m=5,closes=(98,99,100),
                           volume_windows=3,volume_median_5m=2400)
        return replace(base, **kw)
    def key(c):
        return c.mint, c.pair
    def record(c, at, hard=True, *, market=False):
        e = replace(c, observed_at=at, audit_at=at, contract_safe=True, mint_disabled=True,
                    creator="local",seller_wallets=1,flow_at=at,sale_at=at,
                    freeze_disabled=True, largest_pct=12 if hard else 5, top10_pct=30,
                    lp_locked_pct=100)
        approved = set() if hard else {"RUG_GUARD"}
        votes = [dict(agent=name,vote="YES" if name in approved else "NO") for name in s.AGENTS]
        return dict(at=at,source="live",roster=s.MARKET if market else s.ORIGINAL,reference_only=True,
                    event="skip",approved=False,entered=False,faults=[],mint=c.mint,evidence=asdict(e),
                    votes=votes,yes=len(approved),vetoes=[x for x in ("RUG_GUARD","MACRO_CHIEF")
                                                         if x not in approved])
    def hard_history(pool, age=20):
        h = {}
        for i,c in enumerate(pool):
            s.remember(h,record(c,NOW-age-i),NOW)
            assert h[key(c)].reason == "ownership or lock"
        return h
    calls = 0
    def rotate(pool,h,n=3,retries=(),funded=False):
        nonlocal calls
        calls += 1
        original, hints = list(pool), dict(h)
        out, dropped = s._rotate(pool,n,h,retries,NOW,{},funded_search=funded)
        assert pool == original and hints == h and all(any(x is y for y in pool) for x in out)
        return out, dropped
    a,b,c,d = make(1,volume_5m=9000),make(2),make(3),make(4)
    full = [a,b,c,d]
    hard = hard_history(full)
    assert rotate(full, {}) == (full,0)
    assert rotate(full, hard, n=0) == (full,0)
    assert rotate(full[:3], hard) == (full[:3],0)
    assert rotate(full, hard) == ([d],3)  # oldest survives equal severity
    thin = make(5,liquidity_usd=10_000)
    assert rotate([a,b,c,thin], hard) == ([c],2)
    assert rotate([a,b,c,thin], hard_history([a])) == ([b,c],1)
    assert rotate([a,b,c,thin], hard_history([thin])) == ([a,b,c,thin],0)
    assert rotate([a,thin,make(6,sells_5m=0),make(7,age_minutes=1)],hard)[1] == 0
    assert rotate(full, hard, retries=(key(b),key(c))) == ([b],3)
    assert rotate(full, hard, n=2, retries=(key(b),)) == ([d],3)
    assert s._shortlist(full,3,1,{})[0] == a
    one = hard_history([a])
    assert rotate(full, one) == ([b,c,d],1)
    assert rotate(full, one, retries=(key(a),)) == (full,0)
    assert rotate(full, one, retries=((a.mint,"other"),)) == ([b,c,d],1)
    assert rotate(full, hard_history([a],300)) == ([b,c,d],1)
    assert rotate(full, hard_history([a],300.01)) == (full,0)
    # The duration is measured from a qualifying review. Another rejection can renew it.
    renewed = hard_history([a],310)
    fresh = record(a,NOW-10)
    fresh["evidence"].update(largest_pct=5,lp_locked_pct=98)
    s.remember(renewed,fresh,NOW)
    assert renewed[key(a)].at == NOW-10 and rotate(full, renewed) == ([b,c,d],1)
    assert rotate(full, one | hard_history([b,c,d],15))[0] == [a]
    for change in (dict(pair="other"),dict(dex_id="pumpswap"),dict(quote_mint="S")):
        altered = [replace(a,**change),b,c,d]
        assert rotate(altered,one) == (altered,0)
    assert rotate([replace(a,price=160,volume_5m=18_000,liquidity_usd=90_000),b,c,d],
                  one) == ([b,c,d],1)

    # A mature liquid market outside the hourly or directional heuristic.
    old = make(5,age_minutes=2000,volume_1h=100_000,buys_5m=9,sells_5m=11)
    warm = replace(old,dex_id="pumpswap")  # synthetic canonical check false
    assert not s._rank(old)[1] and not s._flow_lead(old,NOW) and s._entry_hint(old,NOW)
    assert not s._entry_hint(warm,NOW)
    assert rotate([a,b,c,warm],one) == ([b,c,warm],1)
    assert rotate([a,b,c,warm],one,funded=True) == ([b,c],1)
    assert rotate([a,b,c,old],one,funded=True) == ([b,c,old],1)
    # A busy but one-sided candidate still satisfies ordinary eligibility.
    busy = make(8,buys_5m=0,sells_5m=20)
    assert rotate([a,b,c,busy,old],one) == ([b,c,busy],1)
    assert rotate([a,b,c,busy,old],one,funded=True) == ([b,c,busy,old],1)

    def weak(age=20, gap=100):
        h = {}
        for stamp in (NOW-age-gap,NOW-age):
            s.remember(h,record(b,stamp,False),stamp)
        return h
    hint = weak()
    assert hint[key(b)].repeated and hint[key(b)].flow_shortfall
    initial = {}
    s.remember(initial,record(b,NOW-40,False),NOW)
    assert rotate(full,initial)[1] == 0
    replay = record(b,NOW-20,False)
    replay["evidence"]["observed_at"] = NOW-40
    s.remember(initial,replay,NOW)
    assert initial[key(b)].at == NOW-40 and rotate(full,initial)[1] == 0
    assert rotate(full, weak(110)) == ([a,c,d],1)
    assert rotate(full, weak(110.01)) == (full,0)
    assert rotate(full, weak(gap=600)) == ([a,c,d],1)
    assert rotate(full, weak(gap=600.01)) == (full,0)
    for field, limits in (("price",(95,105)),("volume_5m",(2250,3750)),
                          ("liquidity_usd",(40_000,60_000))):
        for v in limits:
            row = replace(b,**{field:v})
            assert rotate([a,row,c,d],hint)[1] == 0
    recovered = replace(b,volume_median_5m=2000)
    assert s._flow_lead(recovered,NOW)
    assert rotate([a,recovered,c,d],hint)[1] == 0
    assert rotate([a,replace(recovered,observed_at=NOW-20),c,d],hint)[1] == 1
    assert rotate([a,replace(recovered,volume_median_5m=2000.01),c,d],hint)[1] == 1
    no_gap = {key(b):replace(hint[key(b)],flow_shortfall=False)}
    assert rotate([a,recovered,c,d],no_gap)[1] == 1
    noncanonical = replace(recovered,dex_id="pumpswap")
    other = {key(b):replace(hint[key(b)],venue="pumpswap")}
    assert s._flow_lead(noncanonical,NOW) and not s._entry_hint(noncanonical,NOW)
    assert rotate([a,noncanonical,c,d],other)[1] == 1
    assert rotate([a,recovered,c,d],hard_history([b]))[1] == 1
    assert rotate([a,recovered,c,d],hint,n=2)[1] == 1
    mixed = hard_history([a,c,d]) | hint
    assert rotate(full,mixed) == ([b],3)  # less severe survives
    market = {}
    s.remember(market,record(a,NOW-1,market=True),NOW)
    assert market == {}
    return dict(rotations=calls,bypass_at_capacity=3,all_delayed_survivors=1,
                three_plus_ineligible_survivors=1,hard_seconds=s.HARD_SECONDS,
                soft_seconds=s.SOFT_SECONDS,lookback_seconds=s.LOOKBACK,
                watch_vs_funded_mature=[3,2],watch_vs_funded_busy=[3,4])


if __name__ == "__main__":
    print(json.dumps(verify(),sort_keys=True))
