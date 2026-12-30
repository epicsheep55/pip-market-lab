"""PIP-348 offline operator-code tests. No visit, request, network or logs."""
from copy import deepcopy
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from decimal import Decimal as D, localcontext, ROUND_CEILING
from pathlib import Path
from types import SimpleNamespace as NS
import ast, hashlib, json, math, re, runpy, sys

HERE = Path(__file__).resolve().parent
prior = runpy.run_path(str(HERE / "prior.py"))
STEPS = prior["STEPS"]
FIRST = "ec4987394adaeb0e7a47f3dfdcd20210af9a2a371a260893dc197183292dce19"
NEXT = "2102b7cea06bc2595e9d87eec2abdefa2dfb785432f16894943cb8b24e98abf2"
CURRENT = "38a79423b5d5fe40b5b64935df92ce151b47f19f9d5705aa0aeea025237f5068"


def extract(path, pin, names, env):
    content = path.read_bytes()
    assert hashlib.sha256(content).hexdigest() == pin
    body = [n for n in ast.parse(content).body
            if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in names]
    assert set(names) == {n.name for n in body}
    assert all(not n.decorator_list for n in body)
    exec(compile(ast.Module(body, []), "<reviewed synthetic functions>", "exec"), env)


def isolate(file, pin):
    pred = dict(math=math, json=json, hashlib=hashlib)
    extract(STEPS.parents[1] / "watch_lots/match.py",
            "128ef0d823a3e428bf096da68112a20183bbcb884019a334b1276d49f15fec94",
            "tier number enc sha canonical".split(), pred)
    ve = dict(D=D)
    extract(STEPS / "diagnosis/observe.py",
            "4220f3c7adf18fd59603d480eb9e21393ff790ff392779201bd6f7ee69610dae", ["verified"], ve)
    m = NS(PROGRAMS=("classic", "extension"),
           **{k: v for k, v in pred.items() if k in ("tier", "number", "enc", "sha", "canonical")})
    table = prior["load"]()
    env = dict(m=m, d=NS(verified=ve["verified"]), D=D, re=re, math=math, datetime=datetime,
               localcontext=localcontext, ROUND_CEILING=ROUND_CEILING, S="stable", N="native",
               DEX=("Raydium", "Raydium CLMM", "Raydium CP"),
               read=lambda path: {"rows": table}, SIZE=Path("synthetic"))
    names="age tier opening encode raw impact paths UnsafeReply check stopped perform".split()
    if pin != FIRST:
        names.extend(["verify_date", "ProviderLimit"])
        env["parsedate_to_datetime"] = parsedate_to_datetime
    extract(file, pin, names, env)
    return env


def record(c, buy, amount, out=1000000):
    path = ["stable", "native", c["mint"]] if c["quote_mint"] == "native" else ["stable", c["mint"]]
    if not buy:
        path.reverse()
    legs = []
    raw = amount
    for i, (a, b) in enumerate(zip(path, path[1:])):
        target = c["mint"] in (a, b)
        give = out if i == len(path)-2 else 700000
        leg = dict(ammKey=c["pair"] if target else "1"*31+"4",
                   label="Pump.fun Amm" if target else "Raydium", inputMint=a, outputMint=b,
                   inAmount=str(raw), outAmount=str(give))
        legs.append(dict(swapInfo=leg, bps=10000, percent=100))
        raw = give
    return dict(inputMint=path[0], outputMint=path[-1], inAmount=str(amount), outAmount=str(out),
                otherAmountThreshold=str((out * 9926 + 9999)//10000), slippageBps=74,
                router="metis", swapMode="ExactIn", priceImpact=D("0.25"), routePlan=legs)


def probe(env):
    totals, failures = {}, []
    def test(group, name, result):
        totals[group] = totals.get(group, 0) + 1
        if not result:
            failures.append(name)
    now = 2_000_000
    for key, (amount, *_) in prior["LOOKUP"].items():
        test("principal", str(key), env["opening"](*key) == amount)
    c = dict(mint="1"*31+"2", pair="1"*31+"3", quote_mint="stable", migration_at=1940,
             token_program="classic", sale_at=1880, flow_at=1920, seller_wallets=1,
             creator="1"*31+"5", btc_change_pct=-2, sol_change_pct=-3, volatility_pct=12,
             liquidity_usd=100000, whale_wallets=3)
    def row(at=1940, previous=None, e=None, **change):
        c2 = {**c, **change}
        flags = dict(dex=True, source=True, confirmed=True, same_mint=True, same_pool=True,
                     covered=True, asset=1, pool=2, at=at, migration_at=c2["migration_at"],
                     migration=True, rug=True, macro=False, veto=True)
        return env["encode"](0, now, dict(at=at, evidence=c2), {**flags, **(e or {})}, previous)
    base = row()
    test("row", "inclusive ages and macro separate", base["eligible"] and base["veto"] and not base["macro"])
    test("row", "duplicate", not row(previous=base["market"])["eligible"])
    if "verify_date" in env:
        for bad in ("n/a", c["mint"], c["pair"], "stable", None):
            test("creator", "invalid_or_colliding", not row(creator=bad)["eligible"])
    for k in ("dex", "source", "confirmed", "same_mint", "same_pool", "covered", "migration", "rug"):
        test("row", k, not row(e={k:False})["eligible"])
    for key, value in (("migration_at", 1939.99999), ("sale_at", 1879.99999), ("sale_at", 1921),
                       ("flow_at", 1941), ("at", 1939.99999), ("at", 2001), ("seller_wallets", True),
                       ("quote_mint", "other"), ("token_program", "unsupported")):
        test("row", str((key, value)), not row(**{key:value})["eligible"])
    for changes, tier in (({}, 1000), (dict(whale_wallets=2), 750), (dict(btc_change_pct=None), 500),
                          (dict(liquidity_usd=49999), 500), (dict(liquidity_usd=50000), 750)):
        test("row", str(changes), row(**changes)["tier_bps"] == tier)
    amount = 400103
    for quote in ("stable", "native"):
        c2 = dict(c, quote_mint=quote)
        for buy in (True, False):
            x = record(c2, buy, amount)
            def valid(obj):
                try:
                    return env["check"](obj, c2, buy, amount)["ok"]
                except (env["UnsafeReply"],env.get("ProviderLimit",env["UnsafeReply"])):
                    return False
            test("leg", "clean", valid(x))
            for k,v in (("inputMint","other"), ("outputMint","other"), ("inAmount",str(amount+1)),
                       ("slippageBps",75), ("swapMode","ExactOut"), ("otherAmountThreshold","992599"),
                       ("outAmount","0"), ("errorCode",429), ("transaction","fake"), ("router","bad")):
                test("leg", k, not valid({**x,k:v}))
            for k,v in (("bps",9999), ("percent",99), ("candidateSwaps",[{}])):
                y=deepcopy(x)
                y["routePlan"][0][k]=v
                test("leg", k, not valid(y))
            for k,v in (("ammKey",c2["mint"]), ("inputMint","other"), ("outAmount","2")):
                y=deepcopy(x)
                y["routePlan"][0]["swapInfo"][k]=v
                test("leg", k, not valid(y))
            for value, allowed in ((D(1),True),(D(-1),True),(D("1.00000000000000000000000000001"),False),
                                   (D("-1.000000001"), False), (None,False), ("0",False), (True,False)):
                test("impact", str(value), valid(dict(x,priceImpact=value)) == allowed)
            legacy=deepcopy(x)
            del legacy["priceImpact"]
            test("impact", "missing", not valid(legacy))
            for v, ok in (("0.01",True), ("-0.01",True), ("0.010001",False)):
                test("impact",v,valid(dict(legacy,priceImpactPct=v)) == ok)
            test("adversarial", "dual_impact", not valid(dict(x,priceImpactPct="0.02")))
            test("adversarial", "old_time", not valid(dict(x,createdAt="2001-01-01T00:00:00Z")))
            y = dict(x,feeMint=x["inputMint"],feeBps=100,outAmount="990000",otherAmountThreshold="982674")
            test("adversarial","input_fee_as_output",not valid(y))
    def scenario(failed=None, buy_end=100, gap=2650):
        calls, clock = [], [now]
        env["time"] = NS(sleep=lambda _: clock.__setitem__(0, clock[0]+gap))
        env["ms"] = lambda:clock[0]
        def leg(c, buy, units, decision):
            calls.append((buy,units))
            if buy:
                clock[0] += buy_end
            return dict(ok=not (failed == buy), input=units, minimum=123456,
                        reason="http_429" if failed == buy else "ok", end_ms=clock[0]-decision)
        env["leg"]=leg
        report=dict(decision_ms=now, rows=[dict(base,eligible=False), dict(base,i=1,sale_ms=100000), dict(base,i=2)])
        outcome=env["perform"](report,[dict(evidence=c)]*3)
        return outcome, calls, report
    for fail, count, reason in ((None,2,"indicative_pair"),(True,1,"buy_unavailable"),(False,2,"sale_unavailable")):
        status,calls,report=scenario(failed=fail)
        test("sequence",reason, status==reason and report["selected"]==1 and len(calls)==count
             and calls==[(True,707311),(False,123456)][:count] and report.get("stopped",False)==(fail is not None))
    for gap, count in ((2599,1),(2600,2),(7001,1)):
        test("sequence",str(gap),len(scenario(gap=gap)[1])==count)
    return dict(tested=totals, rejected_expectations=failures, real_prices=0, visits=0)


if __name__ == "__main__":
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
    first=probe(isolate(STEPS / "market/initial-review.txt", FIRST))
    second=probe(isolate(STEPS / "market/second-review.txt", NEXT))
    result=probe(isolate(STEPS / "market/observe_pair.py", CURRENT))
    print(json.dumps(dict(initial=first,second=second,revised=result),indent=2))
    assert len(first["rejected_expectations"])==12 and not second["rejected_expectations"]
    assert not result["rejected_expectations"]
