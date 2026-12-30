"""Pure synthetic probe of a correction before and after status publication."""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace as Obj
import json
import math

HERE = Path(__file__).resolve().parent
PIN = "b69a2b6518d1b0ac382279cf0eda0535e73c6ecd24e79461a2fedd7602ae9d56"


def compute():
    src = (HERE / "Public.txt").read_bytes()
    if sha256(src).hexdigest() != PIN:
        raise ValueError("frozen helpers changed")
    env = dict(Decimal=Decimal, math=math, QUOTE_TTL=60, replace=lambda c,**kw: Obj(**(vars(c)|kw)))
    exec(compile(src, "<isolated trial02 helpers>", "exec"), env)
    env["route_preview"] = Obj(priced=env["priced"])
    build = Obj(mint="token",pair="pool",quote_pool="pool",quote_mint_in_scope="token",
                mint_decimals=6,price=1,quote_full=True,quote_status="verified",impact_pct=.2,
                quote_at=940,exit_quote_at=942,entry_quote_raw=500000,tokens_quote_raw=500000,
                return_quote_raw=499500,quote_usdc_price=1.0)
    order = Obj(**(vars(build)|{"quote_usdc_price":None}))
    def publish(c, at, cycle):
        reason = env["quote_problem"](c, Obj(amount=.50), at)
        row = dict(at=at,cycle=cycle,source="live",quote_coverage=not reason,
                   quote_status=reason or "Two-way quote checked")
        if not reason:
            row.update(quote_at=c.quote_at,exit_quote_at=c.exit_quote_at)
        status = dict(at=at+1,cycle=cycle,phase="watching",scans=[row],mode="live",paper=False)
        status["quote_monitor"] = env["summarize_quotes"](status)
        return status

    found = {}
    def check(name, report, now, expected):
        state = env["_quote_state"](report,now,True,env["_fresh"](report.get("at"),now,135),True,True)
        if state != expected:
            raise ValueError((name, expected, state))
        found[name] = state

    old = publish(build, 950, 8)
    assert old == publish(order, 950, 8)
    assert old["quote_monitor"]["fresh_until"] == 1000
    check("initial",old,951,"recent")
    for rate in (1.001, None):
        corrected = env["check_preview_rate"](build,rate)
        assert not corrected.quote_full and not corrected.quote_pool and not corrected.quote_mint_in_scope
        assert all(getattr(corrected,k) is None for k in ("quote_at","exit_quote_at","entry_quote_raw",
                   "tokens_quote_raw","return_quote_raw","impact_pct","quote_usdc_price"))
        fixed = publish(corrected,970,9)
        assert fixed["quote_monitor"]["fresh_until"] == 0
        check("rate_missing" if rate is None else "rate_changed",fixed,971,"failed")
        assert env["check_preview_rate"](order,rate) is order
    check("same_rate",publish(env["check_preview_rate"](build,1.0),970,9),971,"recent")
    check("unbound_order",publish(order,970,9),971,"recent")
    check("unpublished_correction",old,971,"recent")
    check("original_deadline",old,1000,"recent")
    check("stale_original",old,1000.125,"expired")
    check("stale_rechecked",publish(build,1000.125,9),1001.125,"failed")
    check("aged_status",old,1086.125,"stale")
    for key,value in (("quote_at",940),("exit_quote_at",942),("quote_status","")):
        corrupt = deepcopy(fixed)
        corrupt["scans"][0][key] = value
        check("bad_"+key,corrupt,971,"invalid")
    bad = deepcopy(fixed)
    bad["quote_monitor"] = old["quote_monitor"]
    check("carried_monitor",bad,971,"invalid")
    del bad["quote_monitor"]
    check("monitor_absent",bad,971,"legacy_unverified")
    del bad["at"]
    check("publication_absent",bad,971,"pending")
    missing = deepcopy(fixed)
    del missing["scans"][0]["quote_status"]
    check("reason_absent",missing,971,"invalid")
    return found


def verify():
    if not __debug__:
        raise ValueError("unoptimized Python required")
    found = compute()
    if found != json.loads((HERE / "Expected.json").read_bytes()):
        raise ValueError("publication evidence drift")
    return len(found)


if __name__ == "__main__":
    print(verify())
