"""An optional structured second opinion inside Rug Guard. Never a 13th vote."""
from __future__ import annotations

import asyncio
import json
import os
import time
from dataclasses import replace
from pathlib import Path

import httpx

from core.models import Candidate, Decision
from core.storage import write
from core.voting_engine import tally

FIELDS = ("age_minutes", "liquidity_usd", "lp_locked_pct", "top10_pct", "largest_pct",
          "mint_disabled", "freeze_disabled", "contract_safe", "change_5m", "volume_5m",
          "buys_5m", "sells_5m", "wash_pct", "whale_wallets", "dev_rugs", "dev_dumps",
          "btc_change_pct", "sol_change_pct", "volatility_pct")
SCHEMA = {
    "type": "object",
    "properties": {
        "risk": {"type": "integer", "minimum": 0, "maximum": 10},
        "evidence": {"type": "array", "items": {"type": "string", "enum": list(FIELDS)}},
        "missing_data": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["risk", "evidence", "missing_data"],
    "additionalProperties": False,
}


def _allow(state: Path, now: float) -> bool:
    # Required explicit opt-in, then up to 4 calls per rolling hour, even across restarts.
    path = state / "review_budget.json"
    raw = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"attempts": []}
    attempts = [at for at in raw["attempts"] if now - at < 3600]
    if len(attempts) >= 4:
        return False
    write(path, {"attempts": [*attempts, now]})
    return True


def _review_result(raw: dict, facts: dict) -> tuple[bool, str]:
    row = raw["choices"][0]
    if row["finish_reason"] != "stop":
        raise ValueError
    result = json.loads(row["message"]["content"])
    risk, used = result["risk"], result["evidence"]
    if (set(result) != set(SCHEMA["required"]) or type(risk) is not int or not 0 <= risk <= 10
            or not isinstance(used, list) or not 2 <= len(used) <= len(FIELDS)
            or len(set(used)) != len(used) or any(k not in FIELDS or facts[k] is None for k in used)
            or not isinstance(result["missing_data"], list)
            or any(not isinstance(item, str) for item in result["missing_data"])):
        raise ValueError
    # Emit only vetted keys and our own numeric facts. Never persist model prose.
    details = ", ".join(f"{k}={facts[k]}" for k in used[:3])
    missing = bool(result["missing_data"])
    return risk <= 4 and not missing, f"Grok {risk}/10, {details}" + (", data gaps" if missing else "")


async def review(client: httpx.AsyncClient, c: Candidate, decision: Decision, state: Path) -> Decision:
    if (not decision.approved or c.source != "live"
            or os.getenv("ENABLE_GROK_REVIEW", "").strip().lower() != "true"):
        return decision
    passed, reason = False, "Grok review unavailable"
    key = os.getenv("XAI_API_KEY", "").strip()
    model = os.getenv("XAI_MODEL", "").strip()
    try:
        if (not isinstance(decision.binding, tuple) or len(decision.binding) != 2
                or decision.binding[0] != c):
            reason = "Grok review candidate does not match the ballot"
        elif not key or not model:
            reason = "Grok review enabled without key/model"
        elif not _allow(state, time.time()):
            reason = "Grok hourly review cap reached"
        else:
            facts = {k: getattr(c, k) for k in FIELDS}
            request = {
                "model": model,
                "messages": [
                    {"role": "system", "content": "Assess Solana pool risk from only these public metrics. "
                     "Return risk 0 (lowest) to 10 (highest), at least two distinct evidence field names "
                     "with values present, and any missing critical inputs in missing_data. Percent units are points."},
                    {"role": "user", "content": json.dumps(facts, allow_nan=False)}],
                "response_format": {"type": "json_schema", "json_schema": {
                    "name": "pool_review", "strict": True, "schema": SCHEMA}},
            }
            async with asyncio.timeout(12):
                r = await client.post("https://api.grok.com/v1/chat/completions", json=request,
                                      headers={"Authorization": f"Bearer {key}"},
                                      follow_redirects=False, timeout=11)
                r.raise_for_status()
                passed, reason = _review_result(r.json(), facts)
    except (ValueError, KeyError, IndexError, TypeError, OSError, TimeoutError,
            RecursionError, OverflowError, httpx.HTTPError):
        pass
    # Insufficient or adverse optional review can only downgrade this existing YES.
    votes = [dict(v, vote="YES" if passed else "NO", confidence=v["confidence"] if passed else 0,
                  reason=f"{v['reason']} | {reason}") if v["agent"] == "RUG_GUARD" else v
             for v in decision.votes]
    return replace(tally(votes, decision.faults), binding=decision.binding)
