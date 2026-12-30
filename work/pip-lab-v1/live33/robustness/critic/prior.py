"""PIP-463 offline prior-audit counterfactual. No installed imports or transport."""
from __future__ import annotations

import ast
from dataclasses import make_dataclass, replace
import json
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace as NS


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def scanner(mock, ns):
    # Reconstruct the public model's data fields, with its original literal defaults.
    src = mock["SRC"]
    models = ast.parse((src / "core/models.py").read_text(encoding="utf-8-sig"))
    model, = [n for n in models.body if isinstance(n, ast.ClassDef) and n.name=="Candidate"]
    fields = []
    for field in model.body:
        if isinstance(field, ast.AnnAssign):
            base = (field.target.id, object)
            fields.append(base if field.value is None else (*base,ast.literal_eval(field.value)))
    ns["Candidate"] = make_dataclass("Candidate", fields, frozen=True, slots=True)
    ns["token_links"] = lambda unused: {}
    tree = ast.parse(mock["original_feed"]())
    functions = [n for n in tree.body if isinstance(n,ast.FunctionDef)
                 and n.name in ("_candidate","_count")]
    check(len(functions)==2, "changed quote functions")
    exec(compile(ast.Module(body=functions,type_ignores=[]), "data/feeds.py", "exec"),ns)
    flow, = [n for n in ast.walk(tree) if isinstance(n,ast.AsyncFunctionDef) and n.name=="scan"]
    chosen, = [n for n in ast.walk(flow) if isinstance(n,ast.Assign) and len(n.targets)==1
               and getattr(n.targets[0],"id",None)=="chosen"]
    return compile(ast.Expression(chosen.value), "data/feeds.py", "eval")


def shadow(c, current_report):
    """Illustrative pre-enrichment clearing on failed inspection, never installed."""
    if current_report:
        return c
    # Invalidate affirmative evidence. Preserve any explicit negative findings.
    changes = {k: None for k in ("audit_at","top10_pct","largest_pct","lp_locked_pct")}
    for field in ("contract_safe","mint_disabled","freeze_disabled"):
        if getattr(c,field) is not False:
            changes[field] = None
    return replace(c, **changes)


def run():
    mock = run_path(str(Path(__file__).with_name("outages.py")))
    ns = mock["extract"]()
    choose = scanner(mock,ns)
    now, mint, pool = mock["BASE"], mock["MINT"], mock["PAIR"]
    source = dict(baseToken={"symbol":"TEST"}, pairCreatedAt=(now-3600)*1000)
    quote = ns["_candidate"]((source,mint,pool,1.,30000.), now)
    complete = mock["complete"]()
    check(all(getattr(quote,k) is None for k in ("audit_at","mint_disabled","freeze_disabled",
              "top10_pct","largest_pct","lp_locked_pct","contract_safe")), "prior on raw quote")
    # Enrichment is synthetic and identical on all paths. It supplies no audit proof.
    async def enrich(client, c, data, pair, pending):
        return replace(c,flow_at=now,sale_at=now,seller_wallets=1)
    ns["enrich"] = enrich

    def inspect(candidate, success=False):
        response = mock["Reply"](data=complete) if success else mock["Reply"](503)
        f = mock["Fixture"](ns,[response])
        c = mock["run_now"](ns["_inspect"](f,candidate))
        check(c.observed_at==now and f.client.calls==1, "quote clock or request count")
        check(("RugCheck: HTTP 503" in c.notes) == (not success), "provider status")
        return c

    def verdict(c):
        vote = mock["run_now"](ns["rug_guard"](NS(token=c,now=now)))
        return dict(age=None if c.audit_at is None else now-c.audit_at,
                    vote=vote["vote"], confidence=vote["confidence"])

    cases = {}
    unknown = dict(age=None,vote="NO",confidence=0)
    for tag, age in (("absent",None), ("fresh",599), ("limit",600), ("stale",601)):
        prior = quote if age is None else ns["_audit"](quote,complete,now-age)
        chosen, = eval(choose,dict(replace=replace,quotes={mint:quote},
                                   ranked=[prior],macro={"macro_at":now}))
        check(chosen.audit_at is None and chosen.observed_at==prior.observed_at==now,
              ("unexpected prior carry",tag))
        normal = verdict(inspect(chosen))
        reused = inspect(prior)
        direct = verdict(reused)
        cleared = verdict(shadow(reused,False))
        supported = age is not None and age<=600
        check(normal==unknown and cleared==unknown, ("unsupported",tag))
        check(direct==dict(age=age,vote="YES" if supported else "NO",
                           confidence=85 if supported else 0), ("direct",tag,direct))
        cases[tag] = dict(normal=normal, direct=direct, cleared=cleared)

    clean = inspect(quote,True)
    check(shadow(clean,True) is clean and verdict(clean)==dict(age=0,vote="YES",confidence=85),
          "complete control")
    adverse = ns["_audit"](quote,{**complete,"rugged":True},now-1)
    retained = shadow(inspect(adverse),False)
    check(retained.contract_safe is False and retained.audit_at is None
          and verdict(retained)["vote"]=="NO", "negative finding erased")
    return dict(cases=cases, normal_prior_carry=0, synthetic_direct_yes=2,
                failed_shadow_yes=0, valid_control=True, adverse_retained=True)


if __name__ == "__main__":
    print(json.dumps(run(),sort_keys=True))
