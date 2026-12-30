"""PIP-349. Only read pinned source text. Synthetic necessary conditions, no prices or ballots."""
from ast import parse, unparse, walk, AsyncFunctionDef, If, Return
from collections import Counter
from hashlib import sha256
from pathlib import Path
import sys

assert __debug__ and sys.version_info[:2] == (3, 12)
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
ROOT = Path(__file__).resolve().parents[6] / "outputs/crypto_consensus"
PINS = {
    "agents/risk.py": "71896e665a3c56ad2041e4660cf2f9c9a3b78d2a449cd0d8f53035d0b15d7dee",
    "agents/common.py": "5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1",
    "agents/market.py": "96f07dc35d0ac97749c7a732a4010063c40a6f955b38be7c7cbc7ff9d33c87a3",
    "agents/proof.py": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    "agents/trade.py": "c15791f391a7998c796821523f381e0201c3b1361f05963ed600a21131c3298e",
    "agents/registry.py": "a5b8273ffcaf78b432b5ae35d4a5339fe384fa2002354c7e9dfc032355f54b59",
    "core/models.py": "b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a",
    "core/voting_engine.py": "73ef1fc0ed406bc431dd96e211108bf8aa43f1e5782c311b58c007c7897e6470",
    "core/pipeline.py": "0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687",
    "data/entry_quotes.py": "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
}


def source_check():
    texts = {}
    for path, pin in PINS.items():
        raw = (ROOT / path).read_bytes()
        assert sha256(raw).hexdigest() == pin, path
        texts[path] = raw.decode("utf-8")
    assert "ctx.reference_only" not in texts["agents/risk.py"]
    assert "c.migration_verified is not None" in texts["agents/risk.py"]
    assert "route_risk(c, ctx.plan, ctx.now)" in texts["agents/risk.py"]
    assert "yes >= APPROVALS and not vetoes and not errors" in texts["core/voting_engine.py"]
    assert 'VETOES = frozenset({"RUG_GUARD", "MACRO_CHIEF"})' in texts["core/models.py"]
    assert "APPROVALS = 10" in texts["core/models.py"] and "MAX_AGE = 120" in texts["core/models.py"]
    registry = parse(texts["agents/registry.py"]).body[-1].value
    roster = {k.value: v.id for k, v in zip(registry.keys, registry.values, strict=True)}
    disabled = set()
    for function in parse(texts["agents/trade.py"]).body:
        if isinstance(function, AsyncFunctionDef):
            for branch in function.body:
                if isinstance(branch, If) and unparse(branch.test) == "ctx.reference_only":
                    ret, = [n for n in walk(branch) if isinstance(n, Return)]
                    name, passed = ret.value.args[:2]
                    assert roster[name.value] == function.name and passed.value is False
                    disabled.add(name.value)
    assert disabled == {"POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER"}
    assert len(roster) - len(disabled) == 9 < 10


def control():
    # Symbolic identifiers, never actual addresses. Earlier identity checks assumed.
    return dict(now=1000, mint="asset", pair="pool", creator="origin", quote_mint="WSOL",
        dex_id="pumpswap", audit_at=400, observed_at=880, contract_safe=True, mint_disabled=True,
        freeze_disabled=True, largest_pct=10, top10_pct=40, lp_locked_pct=99, liquidity_usd=25000,
        age_minutes=10, dev_rugs=0, dev_dumps=0, seller_wallets=1, sale_at=880, flow_at=900,
        migration_verified=True, migration_source="Solana finalized · PumpSwap",
        migration_mint="asset", migration_pool="pool", migration_at=910,
        macro_at=400, btc_change_pct=-5, sol_change_pct=-9, volatility_pct=19,
        halted=False, equity_at_least_floor=True, stale=False, positions=2,
        within_limits=True, within_cash=True, within_tenth=True, quote_full=True,
        quote_status="verified", quote_pool="pool", quote_mint_in_scope="asset",
        quote_at=940, exit_quote_at=952, reference_only=True)


def conditions(x):
    """Return necessary checks separately. No route economics or upstream skip propagation."""
    def number(v, low=0, high=1e20):
        return type(v) in (int, float) and low <= v <= high

    def fresh(key, bound):
        return number(x[key]) and 0 <= x["now"] - x[key] <= bound

    assert x["dex_id"] == "pumpswap" and x["quote_mint"] == "WSOL" and x["reference_only"] is True
    largest, group = x["largest_pct"], x["top10_pct"]
    rug = (fresh("audit_at", 600) and fresh("observed_at", 120)
           and all(x[k] is True for k in ("contract_safe", "mint_disabled", "freeze_disabled"))
           and number(largest, 1e-12, 10) and number(group, 1e-12, 40)
           and largest <= group <= 10 * largest + 1e-6 and number(x["lp_locked_pct"], 99, 100)
           and number(x["liquidity_usd"], 25000) and number(x["age_minutes"], 10)
           and not any(number(x[k]) and x[k] > 0 for k in ("dev_rugs", "dev_dumps"))
           and all(x[k] for k in ("mint", "pair", "creator"))
           and type(x["seller_wallets"]) is int and 1 <= x["seller_wallets"] <= 10**9
           and fresh("sale_at", 120) and fresh("flow_at", 120) and x["sale_at"] <= x["flow_at"])
    migration = (x["migration_verified"] is True and bool(x["migration_source"])
                 and bool(x["mint"] and x["pair"]) and x["migration_mint"] == x["mint"]
                 and x["migration_pool"] == x["pair"] and fresh("migration_at", 90))
    btc, sol, vol = x["btc_change_pct"], x["sol_change_pct"], x["volatility_pct"]
    macro = (not x["halted"] and x["equity_at_least_floor"] and fresh("macro_at", 600)
             and number(btc, -100, 1000) and number(sol, -100, 1000) and number(vol, 0, 1000)
             and btc > -6 and sol > -10 and vol < 20
             and (x["migration_verified"] is None or migration)
             and not x["stale"] and x["positions"] < 3
             and x["within_limits"] and x["within_cash"] and x["within_tenth"]
             and x["quote_full"] is True and x["quote_status"] == "verified"
             and x["quote_pool"] == x["pair"] and x["quote_mint_in_scope"] == x["mint"]
             and fresh("quote_at", 60) and fresh("exit_quote_at", 60)
             and 0 <= x["exit_quote_at"] - x["quote_at"] <= 12)
    return rug, macro, migration


def tests():
    start = control()
    assert conditions(start) == (True, True, True)
    cases = {
        (False, True, True): [
            ("audit_at", 399), ("observed_at", 879), ("contract_safe", False),
            ("mint_disabled", None), ("freeze_disabled", 1), ("largest_pct", 10.01),
            ("top10_pct", 40.01), ("largest_pct", 3), ("top10_pct", 9),
            ("lp_locked_pct", 98.99), ("liquidity_usd", 24999), ("age_minutes", 9.99),
            ("dev_rugs", 1), ("dev_dumps", 1), ("creator", ""), ("seller_wallets", 0),
            ("seller_wallets", True), ("sale_at", 879), ("flow_at", 1001), ("sale_at", 901)],
        (True, False, True): [
            ("halted", True), ("equity_at_least_floor", False), ("macro_at", 399),
            ("macro_at", 1001), ("btc_change_pct", -6), ("sol_change_pct", -10),
            ("volatility_pct", 20), ("volatility_pct", -1), ("btc_change_pct", None),
            ("stale", True), ("positions", 3), ("within_limits", False), ("within_cash", False),
            ("within_tenth", False), ("quote_full", False), ("quote_status", "unknown"),
            ("quote_pool", "wrong"), ("quote_mint_in_scope", "wrong"), ("quote_at", 939),
            ("exit_quote_at", 953), ("quote_at", 953), ("exit_quote_at", 1001)],
        (True, False, False): [
            ("migration_verified", False), ("migration_at", 909), ("migration_at", 1001),
            ("migration_source", ""), ("migration_mint", "wrong"), ("migration_pool", "wrong")],
        (True, True, False): [("migration_verified", None)],
        (True, True, True): [("dev_rugs", None), ("dev_dumps", None), ("flow_at", 880)]
    }
    counts = Counter()
    for expected, changes in cases.items():
        for k, v in changes:
            assert conditions(dict(start, **{k: v})) == expected, k
            counts[expected] += 1
    print(len(PINS), "source pins, 1 control,", counts.total(), "single-field variants")
    print("Rug, Macro non-price, migration", dict(counts))


if __name__ == "__main__":
    source_check()
    tests()
