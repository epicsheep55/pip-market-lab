"""Independent negative for pool-derived vault exclusions. Pure vendor reports, no transaction paths."""
from __future__ import annotations
import asyncio
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bindings as b
from lab import T, require
import scenarios as s


def observation(q, case):
    pool, mint, vault = map(s.opaque, (180, 21, 171))
    c = q.model.Candidate(mint, "SYN", .01, T-22, pair=pool, dex_id="pumpswap", quote_mint=q.tok.USDC,
                          liquidity_usd=120000, age_minutes=100)
    holders = [dict(owner=s.opaque(41+i), address=s.opaque(71+i), pct=3) for i in range(10)]
    holders.insert(0, dict(owner=pool, address=vault, pct=16))
    row = dict(pubkey=c.pair, mintA=c.mint, mintB=q.tok.USDC,
               lp=dict(lpLockedPct=100, lpLockedUSD=120000, lpUnlocked=0))
    report = dict(mint=mint, creator=s.opaque(33), tokenProgram=q.tok.TOKEN_PROGRAM,
                  rugged=False, risks=[], score_normalised=12,
                  token=dict(isInitialized=True, supply=10**15, mintAuthority=None, freezeAuthority=None),
                  topHolders=holders, markets=[row])
    if case in ("wrong_address", "wrong_vault_owner", "wrong_vault_mint"):
        pass
    else:
        b.change(q, c, report, case)
    side = "B" if row.get("mintB") == mint and row.get("mintA") != mint else "A"
    row["liquidity"+side] = s.opaque(198) if case == "wrong_address" else vault
    row["liquidity"+side+"Account"] = dict(owner=s.opaque(120) if case=="wrong_vault_owner" else pool,
                                          mint=s.opaque(122) if case=="wrong_vault_mint" else mint)
    result = q.feeds._audit(c, report, T-18)
    require((result.top10_pct, result.largest_pct) in ((30., 3.),(43., 16.)), "unexpected grouping")
    return dict(lock=result.lp_locked_pct, top10=result.top10_pct, largest=result.largest_pct,
                pre_sale_issues=len(q.risk.rug_issues(result, T)))


async def compare(**kw):
    q, _ = b.setup(**kw)
    yes = ["canonical","reversed","unrelated_market","other_asset_elsewhere"]
    controls = ["locked_99","wrong_address","wrong_vault_owner","wrong_vault_mint"]
    inputs = yes + controls + list(b.NEGATIVE)
    results = {k:observation(q,k) for k in inputs}
    survivors = [k for k in b.NEGATIVE if results[k]["largest"] == 3.]
    require(all(results[k]["largest"] == 3. and results[k]["pre_sale_issues"] == 0 for k in yes),
            "valid binding lost")
    require(all(results[k]["largest"] == 16. and results[k]["pre_sale_issues"] >= 2 for k in controls),
            "unsupported vault exclusion")
    require(not s.lab.ATTEMPTS, "forbidden call")
    for name in s.lab.PINS:
        s.lab.read(name)
    b.check_archive()
    return dict(original=b.ARCHIVE, source=s.lab.PINS["data/feeds.py"], checker=b.pin(Path(__file__)),
                binding_code=b.pin(HERE/"bindings.py"), cases=results, unsupported_exclusions=survivors,
                valid_exclusions=yes, deliberately_retained=controls, external_calls=0)


if __name__ == "__main__":
    print(json.dumps(asyncio.run(compare()), indent=2, sort_keys=True))
