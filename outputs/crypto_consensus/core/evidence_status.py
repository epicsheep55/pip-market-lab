"""Describe evidence separately from the worker, wallet and buy decision."""
from __future__ import annotations

import os

from agents.proof import dev_complete, migration_problem, quote_problem, social_complete, volume_complete
from core.models import Candidate, MAX_SLIPPAGE_PCT, Plan


def enabled(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() == "true"


def _default(source: str) -> str:
    if source == "x":
        if enabled("ENABLE_WEIR"):
            return "Weir · waiting for eligible token"
        if enabled("ENABLE_X_SOCIAL"):
            return "X API · waiting for eligible token"
        if enabled("ENABLE_X_EXPORT"):
            return "X export · waiting for data"
        return "off · no X post feed"
    if enabled("ENABLE_TELEGRAM_BOT"):
        return "Telegram bot · waiting for activity"
    if enabled("ENABLE_TELEGRAM_EXPORT"):
        return "Telegram export · waiting for data"
    if enabled("ENABLE_TELEGRAM_PUBLIC"):
        return "public channel sizes only"
    return "off · no Telegram post feed"


def describe(c: Candidate, p: Plan, now: float) -> dict:
    x, tg = (social_complete(c, now, key) for key in ("x", "tg"))
    tg = tg and c.tg_forwarded is not None and (c.x_at is None or c.tg_x_copies is not None)
    dev = dev_complete(c, now)
    route = quote_problem(c, p, now)
    migration_issue = migration_problem(c, now)
    volume = volume_complete(c, now)
    quote = c.quote_check or "not checked"
    if not route:
        quote = (f"{'Jupiter' if c.source == 'live' else 'Demo'} · "
                 f"{c.entry_quote_raw/1e6:.2f} → {c.return_quote_raw/1e6:.6f} USDC min, before network costs")
        if c.source == "live":
            # A complete quote can still fail the impact check. Keep the
            # original result separate from the count of measured routes.
            impact = (f"{c.impact_pct:.3f}%" if c.impact_pct <= MAX_SLIPPAGE_PCT
                      else f"above {MAX_SLIPPAGE_PCT:g}%")
            quote += f" · Highest impact {impact}"
    dev_status = c.dev_status or ("Prior history checked" if dev else "Creator history incomplete")
    if c.dev_rugs or c.dev_dumps:
        # A verified warning can block a trade even when the rest of the
        # investigation has not completed. Keep the reason free of identifiers.
        scope = ("on a prior launch" if "prior mint" in dev_status or "prior launches flagged" in dev_status
                 else "on this launch" if "on this mint" in dev_status else "during the review")
        flags = "rug and sale" if c.dev_rugs and c.dev_dumps else "rug" if c.dev_rugs else "sale"
        dev_status = f"Adverse creator activity · {flags} flag {scope}"
        if "confirmed warning retained" in (c.dev_status or ""):
            dev_status += " · other checks incomplete"
    if c.dev_at and not dev and not (c.dev_rugs or c.dev_dumps):
        dev_status = "Creator evidence incomplete or expired"
    volume_status = c.volume_status or "Waiting for earlier 5m windows"
    if not volume and c.volume_median_5m is not None:
        volume_status = "5m baseline ready, recent wallet flow missing"
    return {
        "dev_coverage": dev, "dev_status": dev_status,
        "social_coverage": x and tg, "x_coverage": x, "tg_coverage": tg,
        "x_status": (c.x_status if c.x_status not in ("", "off")
                     else "activity observed" if x else _default("x")),
        "tg_status": (c.tg_status if c.tg_status not in ("", "off")
                      else "activity observed" if tg else _default("tg")),
        "x_link": c.x_link, "tg_link": c.tg_link,
        "tg_members": c.tg_members, "tg_public_status": c.tg_public_status,
        "migration_coverage": not migration_issue,
        "migration_status": migration_issue or c.migration_status or "Verified",
        "quote_coverage": not route, "quote_status": route or "Two-way quote checked",
        "volume_coverage": volume, "volume_status": volume_status,
        "quote_check": quote,
        "market_context": next((s for s in c.notes if s.startswith("Binance Web3 · context only · ")), ""),
    }


def source_summary(scans: list[dict], *, market=False) -> dict[str, str]:
    """No probes are reported as successful solely because a setting is enabled."""
    out = {}
    for key, label in (("dev", "Creator"), ("x", "X"), ("tg", "Telegram"),
                       ("migration", "Migration"), ("quote", "Entry/exit"), ("volume", "Volume")):
        if market and key in ("x", "tg", "dev"):
            continue
        if not scans:
            out[label] = _default(key) if key in ("x", "tg") else "waiting for candidates"
            continue
        count = sum(row[key + "_coverage"] for row in scans)
        detail = next((row[key + "_status"] for row in scans if not row[key + "_coverage"]), "")
        out[label] = f"{count}/{len(scans)} complete" + (f" · {detail}" if detail else "")
    if not market:
        out["Social"] = f"{sum(s['social_coverage'] for s in scans)}/{len(scans)} both post samples"
    return out
