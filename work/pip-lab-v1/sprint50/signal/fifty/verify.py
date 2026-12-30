"""Synthetic offline trial03 checks. Save only counts, case labels and source pins."""
import ast
import asyncio
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
OP = HERE.parents[2] / "live33/fixed/operator"
STAGE = OP / "trial03"
PIN = "0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6"
V4 = "c649862aeb6ae6d13737f9af40f22fbd14a40ae953da05776a1c734758d9387f"
DESIGN = "f49f10c713b3289921f268d3a55f672aa16f52192c7e3cb7529014f270ea9a75"
assert sys.version_info[:2] == (3, 12) and __debug__ and sys.flags.isolated
assert sys.dont_write_bytecode and sys.flags.no_site


def blocked(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto", "socket.gethostbyname"):
        endpoint = args[0] if event in ("socket.getaddrinfo", "socket.gethostbyname") else args[-1]
        host = endpoint[0] if type(endpoint) is tuple else endpoint
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise RuntimeError("offline")


sys.addaudithook(blocked)


def pinned(path, expected):
    data = path.read_bytes()
    assert path.resolve() == path and sha256(data).hexdigest() == expected
    return data


def assignment(tree, name):
    value, = [n.value for n in tree.body if isinstance(n, ast.Assign)
              and ast.unparse(n.targets[0]) == name]
    return value


pinned(HERE / "Plan.md", DESIGN)
manifest = json.loads(pinned(STAGE.with_suffix(".json"), PIN))
literal = assignment(ast.parse(pinned(OP / "sixty/v4.py", V4)), "REFERENCE")
assert ast.unparse(literal.func) == "dict" and not literal.args
BOOK = {k.arg: ast.literal_eval(k.value) for k in literal.keywords}
modules = ("agents/__init__", "agents/common", "agents/market", "agents/proof", "agents/registry",
           "agents/risk", "agents/strength", "agents/trade", "core/__init__", "core/limits",
           "core/models", "core/voting_engine")
for name in modules:
    pinned(STAGE / (name + ".py"), manifest[name + ".py"])
sys.path.insert(0, str(STAGE))
try:
    from core.models import Candidate
    from core.voting_engine import VotingEngine, tally
finally:
    sys.path.pop(0)
for name in modules:
    key = name.removesuffix("/__init__").replace("/", ".")
    assert Path(sys.modules[key].__file__).resolve() == STAGE / (name + ".py")


def constant(path, name):
    return ast.literal_eval(assignment(ast.parse(pinned(STAGE / path, manifest[path])), name))


USDC = constant("live/tokens.py", "USDC")
WSOL = constant("live/tokens.py", "WSOL")
SPL = constant("data/feeds.py", "SPL")
NEW = constant("live/tokens.py", "TOKEN_2022")
NOW = 1000.
source = HERE / "independent.py"
validate = runpy.run_path(str(source))["validate"]


def fictional(label):
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    value = int.from_bytes((label.encode("ascii") * 32)[:32])
    result = ""
    while value:
        value, n = divmod(value, 58)
        result = alphabet[n] + result
    return result


def fixture():
    mint, pool, creator = map(fictional, ("X", "Y", "Z"))
    return Candidate(mint=mint, pair=pool, symbol="TEST", source="live", price=1.,
        observed_at=990., liquidity_usd=49000., age_minutes=30., contract_safe=True,
        audit_at=991., mint_disabled=True, freeze_disabled=True, largest_pct=4.,
        top10_pct=25., lp_locked_pct=100., creator=creator, dev_status="history not requested",
        quote_mint=USDC, token_program=SPL, mint_check="verified", mint_decimals=6,
        dex_id="pumpswap", migration_mint=mint, migration_pool=pool, migration_verified=True,
        migration_source="Solana finalized · PumpSwap", migration_at=992.,
        btc_change_pct=.5, sol_change_pct=1., volatility_pct=4., macro_at=993.,
        seller_wallets=1, sale_at=985., flow_at=994., quote_full=True, quote_status="verified",
        quote_mint_in_scope=mint, quote_pool=pool, quote_at=995., exit_quote_at=998.,
        entry_quote_raw=500000, tokens_quote_raw=503728, return_quote_raw=515000,
        impact_pct=.25, quote_usdc_price=1.)


async def suite():
    engine = VotingEngine()
    allowed, refused = [], []
    c = fixture()
    empty = replace(c, quote_full=False, quote_status="", quote_at=None, exit_quote_at=None,
                    entry_quote_raw=None, tokens_quote_raw=None, return_quote_raw=None,
                    impact_pct=None, quote_pool="", quote_mint_in_scope="", quote_usdc_price=None)

    async def genuine(label, item, yes, migration, rug, macro, amount=500000):
        decision, plan = await engine.evaluate(item, BOOK, NOW)
        original = deepcopy((item, plan, decision, BOOK))
        r = validate(item, plan, decision, NOW, BOOK)
        assert original == (item, plan, decision, BOOK), label
        assert r == dict(migration=migration, rug=rug, macro=macro, amount=amount, yes=yes), label
        assert all(type(r[k]) is bool for k in ("migration", "rug", "macro"))
        assert type(r["amount"]) is int and type(r["yes"]) is int
        allowed.append(label)
        return decision, plan

    d, p = await genuine("complete", c, 4, True, True, True)
    await genuine("flat", replace(c, tokens_quote_raw=496300, return_quote_raw=492628), 3, True, True, False)
    await genuine("one_short", replace(c, return_quote_raw=514999), 3, True, True, False)
    await genuine("wrapped", replace(c, quote_mint=WSOL, token_program=NEW,
                  mint_check="verified · restricted routes"), 4, True, True, True)
    for rate, minimum in [(.995, 517588), (1.005, 517375)]:
        for delta in (0, -1):
            await genuine(f"bound_{rate}_{delta}", replace(c, quote_usdc_price=rate,
                          tokens_quote_raw=508000, return_quote_raw=minimum+delta),
                          4 if delta == 0 else 3, True, True, delta == 0)
    for label, changes, count, migration, rug, size in [
        ("no_quote", {}, 2, True, True, 500000),
        ("missing_sale", {"sale_at": None}, 1, True, False, 500000),
        ("missing_macro", {"macro_at": None, "btc_change_pct": None}, 2, True, True, 500000),
        ("sale_stale", {"sale_at": 879}, 1, True, False, 500000),
        ("migration_missing", {"migration_verified": None}, 1, False, True, 500000),
        ("migration_refused", {"migration_verified": False}, 1, False, True, 500000),
        ("migration_stale", {"migration_at": 909}, 1, False, True, 500000),
        ("contract_refused", {"contract_safe": False}, 1, True, False, 500000),
        ("issuer_warning", {"dev_dumps": 1}, 1, True, False, 500000),
        ("missing_audit", {"audit_at": None}, 1, True, False, 500000),
        ("unknown_issuer", {"creator": ""}, 1, True, False, 500000),
        ("no_depth", {"liquidity_usd": None}, 1, True, False, 500000),
        ("larger_target", {"liquidity_usd": 50000}, 2, True, True, 750000),
        ("largest_target", {"liquidity_usd": 100000, "whale_wallets": 3}, 2, True, True, 1000000),
        ("noncalm", {"liquidity_usd": 100000, "volatility_pct": 13}, 2, True, True, 500000),
        ("boundaries", {"audit_at": 400, "sale_at": 880, "flow_at": 880,
                        "migration_at": 910, "top10_pct": 40, "largest_pct": 10,
                        "age_minutes": 10, "lp_locked_pct": 99}, 2, True, True, 500000),
    ]:
        await genuine(label, replace(empty, **changes), count, migration, rug, False, size)
    await genuine("discovery_only", Candidate(c.mint, "TEST", 1., 990., pair=c.pair,
                  dex_id="pumpswap", quote_mint=USDC), 0, False, False, False)

    def conflict(label, token=c, plan=p, decision=d, now=NOW, book=BOOK, rebind=True):
        if rebind:
            decision = replace(decision, binding=(token, plan))
        try:
            validate(token, plan, decision, now, book)
        except ValueError as ex:
            assert str(ex) == "reference evidence conflict"
            refused.append(label)
        else:
            raise AssertionError(label)

    for field, value in {
        "mint": "bad", "pair": c.mint, "source": "mock", "creator": c.pair,
        "quote_mint": c.mint, "token_program": NEW, "mint_check": "", "mint_decimals": True,
        "migration_verified": None, "migration_mint": c.pair, "migration_pool": c.mint,
        "migration_at": 909, "migration_source": "unverified", "dex_id": "other",
        "contract_safe": 1, "freeze_disabled": False, "mint_disabled": None, "audit_at": 399,
        "lp_locked_pct": 98.9999, "top10_pct": 40.0001, "largest_pct": 10.0001,
        "age_minutes": 9.9, "dev_rugs": 1, "dev_dumps": True, "dev_status": "issuer sale",
        "seller_wallets": True, "flow_at": 980, "sale_at": 879, "observed_at": 879,
        "macro_at": 399, "quote_at": 939, "exit_quote_at": 994, "quote_full": False,
        "quote_status": "unverified", "impact_pct": 1.00001, "quote_usdc_price": None,
        "quote_pool": c.mint, "quote_mint_in_scope": c.pair, "entry_quote_raw": 499999,
        "tokens_quote_raw": 0, "return_quote_raw": 514999,
    }.items():
        conflict("token_" + field, token=replace(c, **{field: value}))
    conflict("changed_binding", token=replace(c), rebind=False)
    conflict("unbound_plan", plan=replace(p), rebind=False)
    conflict("stale_at_ballot", now=1065.)
    conflict("nonfinite_time", now=float("nan"))
    conflict("nonfinite_price", token=replace(c, price=float("inf")))
    conflict("excessive_duration", token=replace(c, quote_at=980.))
    for field, value in {"cash": 8., "funded": True, "risk_mode": "balance_no_pause",
                         "reference_only": False, "positions": [1], "armed": True,
                         "pending": 0, "connected": True, "entry_strategy": "strength"}.items():
        conflict("profile_" + field, book=dict(BOOK, **{field: value}))
    for field, value in {"gas_usd": .01, "fee_pct": 0., "slippage_pct": 0., "amount": .75}.items():
        conflict("plan_" + field, plan=replace(p, **{field: value}))
    for field, value in {"approved": True, "yes": True, "faults": ("test",),
                         "vetoes": ("MACRO_CHIEF",), "votes": d.votes[:-1]}.items():
        conflict("decision_" + field, decision=replace(d, **{field: value}))
    for field, value in {"confidence": True, "agent": "MACRO_CHIEF", "reason": " ",
                         "vote": "ABSTAIN", "extra": 1}.items():
        changed = (dict(d.votes[0], **{field: value}), *d.votes[1:])
        conflict("ballot_" + field, decision=replace(d, votes=changed))
    conflict("unordered", decision=replace(d, votes=tuple(reversed(d.votes))))
    for v in d.votes:
        if v["vote"] == "NO":
            changed = [dict(x, vote="YES") if x is v else x for x in d.votes]
            conflict("forged_" + v["agent"], decision=tally(changed))
    assert len(set(allowed + refused)) == len(allowed) + len(refused)
    return {"original_decisions_checked": len(allowed), "conflicts_rejected": len(refused),
            "original_cases": allowed, "conflict_cases": refused}


if __name__ == "__main__":
    checks = asyncio.run(suite())
    result = dict(synthetic_only=True, trial03_sha256=PIN, reference_source_sha256=V4,
                  verifier_sha256=sha256(source.read_bytes()).hexdigest(),
                  test_sha256=sha256(Path(__file__).read_bytes()).hexdigest(), **checks)
    raw = (json.dumps(result, indent=2) + "\n").encode()
    path = HERE / "Checks.json"
    if sys.argv[1:] == ["save"]:
        with path.open("xb") as f:
            f.write(raw)
    else:
        assert sys.argv[1:] == [] and path.read_bytes() == raw
    print("Checked", checks["original_decisions_checked"], "original synthetic decisions and",
          checks["conflicts_rejected"], "conflicts. SHA256", result["verifier_sha256"])
