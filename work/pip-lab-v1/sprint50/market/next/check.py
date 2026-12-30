"""PIP-332 M1. Inspect closed anonymous records and test the staged voter boundary only."""
import asyncio
from collections import Counter
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sys

LAB = Path(__file__).resolve().parents[3]
OP = LAB / "live33/fixed/operator"
STAGE = OP / "trial04"
MODS = (
    "agents/__init__.py", "agents/common.py", "agents/market.py", "agents/proof.py",
    "agents/registry.py", "agents/risk.py", "agents/strength.py", "agents/trade.py",
    "core/__init__.py", "core/limits.py", "core/models.py", "core/voting_engine.py",
)


def checked(name, digest):
    path = OP / name
    assert path.resolve() == path and path.is_relative_to(OP)
    data = path.read_bytes()
    assert sha256(data).hexdigest() == digest, name
    return data


def sources():
    old = json.loads(checked("trial03.json",
        "0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6"))
    new = json.loads(checked("trial04.json",
        "7a44529f316da0eff425c6e18678a4247f873781fe2b56b9747586b1655cef7e"))
    reg = json.loads(checked("sixty/one/Research.json",
        "7d3f8b0e2c73f1fa41258b45dc6e964b491fd3e39bb415ebd13525d9bc8372a5"))
    checked("trial03.json", reg["trial"])
    # Read the reader as text only. Do not import it or start any acquisition.
    v4 = checked("sixty/v4.py", reg["code"]).decode("utf-8")
    assert "LAB = HERE.parent / 'trial03'" in v4
    diff = sorted(k for k in set(old) | set(new) if old.get(k) != new.get(k))
    assert diff == ["data/entry_quotes.py", "tests/test_reference_wake.py"]
    for name in MODS + ("core/pipeline.py",):
        assert old[name] == new[name]
        assert checked("trial04/" + name, new[name]) == checked("trial03/" + name, old[name])
    for profile in ("profile", "transport"):
        view = reg[profile]
        assert view["reference_only"] is True and all(view[k] is False for k in
            ("armed", "authorized", "connected", "pending"))
    assert reg["profile"]["equity"] == 8 and reg["profile"]["cash"] == 7.4
    assert reg["transport"]["funded"] is False
    return reg["profile"], diff


def archived():
    detail = json.loads(checked("sixty/one/Detail.json",
        "6cf05fc64f57f426b1080a0ddfeaa5ca46f50286b21d3491f20423766d3f2c6f"))
    obs = json.loads(checked("sixty/one/Observations.json",
        "15252cf2382283e680e591e04d9ef4641b5c2747015837e8d62fd41ad0bf6b92"))
    rows = {(c["position"], r["slot"]): r for c in obs["cycles"] for r in c["rows"]}
    diag = {(r["position"], r["slot"]): r for r in detail["diagnostics"]}
    assert len(rows) == len(diag) == len(detail["diagnostics"]) == 36
    assert len(rows) == sum(len(c["rows"]) for c in obs["cycles"]) and rows.keys() == diag.keys()
    assert all(len(d["votes"]) == 12 and all(type(v) is bool for v in d["votes"].values())
               and d["yes"] == sum(d["votes"].values()) for d in diag.values())
    overlaps = sum(r["coin"] == r["pool"] for r in rows.values())
    macro = sum(r["votes"]["MACRO_CHIEF"] for r in diag.values())
    # Mismatched time units in the closed format. batch_publish is Unix ns.
    gap_ns = obs["until_us"] * 1000 - obs["cycles"][-1]["batch_publish"][0]
    assert overlaps == 36 and macro == 0 and gap_ns > 90_000_000_000
    return dict(equal_coin_pool_ordinals=overlaps, macro_yes=macro,
                screen_states=dict(Counter(s["health"]["state"] for s in detail["screens"])),
                final_publication_to_safety_cutoff_ns=gap_ns)


async def voters(book):
    # Only pinned computation modules. No pipeline, transport, wallet or release imports.
    from core.models import AGENTS, Candidate
    from core.voting_engine import VotingEngine
    from agents.strength import ORIGINAL
    assert ORIGINAL == "flip12-v1"
    # Abstract voter-only example from the 74 bps band witness in challenge/native.
    # These labels are deliberately not public keys. No source record can be made from it.
    c = Candidate(mint="example-asset", symbol="FICTION", pair="example-pool", price=1.,
        observed_at=990, dex_id="pumpswap", age_minutes=60, liquidity_usd=51000.,
        mint_disabled=True, freeze_disabled=True, top10_pct=30., largest_pct=7.,
        contract_safe=True, lp_locked_pct=100., creator="example-maker",
        btc_change_pct=.5, sol_change_pct=1., volatility_pct=4., macro_at=990,
        audit_at=990, migration_verified=True, migration_at=991,
        migration_source="Solana finalized · PumpSwap", migration_pool="example-pool",
        migration_mint="example-asset", seller_wallets=1, flow_at=991, sale_at=990,
        quote_at=993, exit_quote_at=999, entry_quote_raw=600000, tokens_quote_raw=605486,
        return_quote_raw=610000, impact_pct=.5, quote_pool="example-pool",
        quote_mint_in_scope="example-asset", quote_status="verified", quote_full=True,
        mint_decimals=6, quote_usdc_price=1.)
    tests = {
        "threshold": (c, "YYY"),
        "one_micro_less": (replace(c, return_quote_raw=609999), "YYN"),
        "below_par": (replace(c, quote_usdc_price=.999), "YYN"),
        "wrong_size": (replace(c, entry_quote_raw=750000), "YYN"),
        "no_attributable_sale": (replace(c, sale_at=None), "YNY"),
        "market_91s": (replace(c, observed_at=909), "YYY"),
        "migration_91s": (replace(c, migration_at=909), "NYN"),
    }
    results = {}
    engine = VotingEngine()
    for name, (candidate, expected) in tests.items():
        d, plan = await engine.evaluate(candidate, book, now=1000)
        assert not d.approved and not d.faults and d.binding == (candidate, plan)
        assert plan.amount == .60 and plan.gas_usd == .02
        votes = {v["agent"]: v["vote"] for v in d.votes}
        assert tuple(votes) == AGENTS and len(votes) == 12
        assert all(votes[k] == "NO" for k in ("SNIPER_EXEC", "POSITION_SIZER", "EXIT_MANAGER"))
        roles = ("MIGRATION", "RUG_GUARD", "MACRO_CHIEF")
        pattern = "".join(votes[k][0] for k in roles)
        assert pattern == expected and set(d.vetoes) == {k for k in roles[1:] if votes[k] != "YES"}
        results[name] = dict(migration_rug_macro=pattern, yes=d.yes, approved=d.approved)
    return results


def main():
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
            and sys.flags.no_site and sys.flags.dont_write_bytecode and len(sys.argv) == 1):
        raise SystemExit("Use Python 3.12 -B -I -S with no arguments.")
    book, differences = sources()
    archive = archived()
    before = set(sys.modules)
    sys.path.insert(0, str(STAGE))
    try:
        results = asyncio.run(voters(book))
    finally:
        sys.path.pop(0)
    added = set(sys.modules) - before
    assert not any(k.split(".")[0] in {"data", "live", "httpx", "discovery"} for k in added)
    assert {Path(sys.modules[k].__file__).resolve() for k in added
            if k.split(".")[0] in {"agents", "core"}} == {STAGE / k for k in MODS}
    print(json.dumps(dict(manifest_changes=differences, closed=archive,
                          synthetic_voters_only=results), indent=2))


if __name__ == "__main__":
    main()
