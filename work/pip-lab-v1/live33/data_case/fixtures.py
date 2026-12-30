"""Invented projections only. No scanner, network or filesystem readers."""
from hashlib import sha256
import json

AGENTS = ("WHALE_TRACKER", "DEV_WATCHER", "RUG_GUARD", "X_SENTIMENT",
          "VOLUME_ANALYST", "LIQUIDITY_WARDEN", "TG_SCANNER", "MIGRATION",
          "POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER", "MACRO_CHIEF")


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             allow_nan=False).encode("utf-8")).hexdigest()


def anchor(row):
    """Stand-in for a separately retained projection fixed before the test."""
    e = row["evidence"]
    return {"synthetic": True, "cycle": row["cycle"], "mint": row["mint"],
            "pair": e["pair"], "at": row["at"], "quote_at": e["quote_at"],
            "exit_quote_at": e["exit_quote_at"], "asset":"USDC", "amount_raw": 500000,
            "decision_sha256": digest(row)}


def example(label="A"):
    if label not in ("A", "B"):
        raise ValueError("unknown fictional case")
    shift = int(label == "B")
    alias, pool = "fixture-" + label, "pool-" + label
    at = 2000000000
    votes = [{"agent": role, "vote": "NO" if role in ("TG_SCANNER","X_SENTIMENT") else "YES",
              "confidence": 80 + shift, "reason": "fictional"} for role in AGENTS]
    e = {"mint": alias, "symbol": "SAMPLE", "pair": pool, "source": "live", "observed_at":at-15,
         "dex_id": "pumpswap", "migration_verified": True, "migration_at": at - 10,
         "migration_pool": pool, "migration_mint": alias, "migration_source": "fictional",
         "contract_safe": True, "audit_at": at-9, "macro_at": at-8,
         "quote_full": True, "quote_status":"verified", "quote_pool": pool,
         "quote_mint_in_scope": alias, "entry_quote_raw":500000,
         "tokens_quote_raw": 80 + shift, "return_quote_raw":498000 - shift,
         "quote_at":at-6+shift, "exit_quote_at":at-3+shift,
         "impact_pct":0.1, "quote_usdc_price":1}
    row = {"cycle":17, "at":at, "mode":"live", "source":"live", "event":"approval",
           "mint":alias, "symbol":"SAMPLE", "evidence":e, "evidence_hash":digest(e),
           "votes":votes, "yes":10, "vetoes":[], "faults":[], "approved":True,
           "entered":False, "reference_only":False, "quote_coverage":True,
           "migration_coverage":True, "amount":0.5, "plan":{"amount":0.5}}
    return row, anchor(row)
