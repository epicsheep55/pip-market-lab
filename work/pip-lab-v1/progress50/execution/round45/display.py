"""A read-only explanation of one public reference skip before dashboard projection."""
from decimal import Decimal
from fractions import Fraction
import re

_RAW = ("entry_quote_raw", "tokens_quote_raw", "return_quote_raw")
_OVER = r"Impact ([0-9]{1,3}(?:[.][0-9]{1,64})?)% exceeds the 1% cap"
_COST = "Entry and immediate exit could cost over 5% before rent"


def _num(x, ceiling=10**20):
    return type(x) in (int, float) and 0 <= x <= ceiling


def _units(x):
    return type(x) is int and 0 < x < 2**64


def _cash(x):
    return f"{x // 1000000}.{x % 1000000:06d}" if _units(x) else "unknown"


def _age(a, b, at):
    if not all(map(_num, (a, b, at))):
        return "unknown"
    a, b, at = (Fraction(str(x)) for x in (a, b, at))
    if not 0 <= b - a <= 12:
        return "bad_sequence"
    if at < b:
        return "future"
    return "stale" if at - a > 60 else "within_60s"


def _macro(row):
    votes, vetoes = row.get("votes"), row.get("vetoes")
    if (type(votes) is not list or len(votes) > 12 or type(vetoes) is not list
            or vetoes.count("MACRO_CHIEF") != 1):
        return ""
    matching = [v for v in votes if type(v) is dict and v.get("agent") == "MACRO_CHIEF"]
    if len(matching) != 1 or matching[0].get("vote") != "NO":
        return ""
    reason = matching[0].get("reason")
    return reason if type(reason) is str and len(reason) <= 512 else ""


def _at_stage(status):
    """Accept only known, complete public formats. Never expose the original text."""
    stage = re.fullmatch(_OVER + r" on (entry · exit quote skipped|exit)", status)
    if stage and 1 < Decimal(stage[1]) <= 100:
        if stage[2] == "exit":
            return "sale_observed", "impact"
        return "buy_observed", "impact_exit_skipped"
    mixed = re.fullmatch(r"(entry|exit) (?:unsupported SOL bridge|unsupported intermediate asset) · " + _OVER, status)
    if mixed and 1 < Decimal(mixed[2]) <= 100:
        return ("buy_observed" if mixed[1] == "entry" else "sale_observed"), "route_and_impact"
    failed = re.fullmatch(r"(entry|exit) (malformed quote|quote timed out|unsupported SOL bridge|unsupported intermediate asset)", status)
    if failed:
        return ("buy_observed" if failed[1] == "entry" else "sale_observed"), "route_failure"
    if status == "unsupported venue or quote asset":
        return "unknown", "unsupported"
    return "unknown", "unknown"


def _bound(row, evidence):
    mint, pool = evidence.get("mint"), evidence.get("pair")
    amount = row.get("amount")
    plan = row.get("plan")
    return (type(mint) is str and type(pool) is str and bool(mint.strip()) and bool(pool.strip())
            and mint != pool and mint == row.get("mint") == evidence.get("quote_mint_in_scope")
            and pool == evidence.get("quote_pool") and _num(amount)
            and ("plan" not in row or (type(plan) is dict and _num(plan.get("amount")) and plan["amount"] == amount))
            and all(_units(evidence[k]) for k in _RAW)
            and Fraction(str(amount))*1000000 == evidence["entry_quote_raw"]
            and "quote_usdc_price" in evidence and evidence["quote_usdc_price"] is None)


def explain(row, *, viewed_at=None):
    """No clock, persistence, identifiers, free text or permission output."""
    if (type(row) is not dict or row.get("mode") != "live" or row.get("source") != "live"
            or row.get("event") != "skip" or row.get("reference_only") is not True
            or row.get("entered") is not False or row.get("approved") is not False):
        return {}
    e = row.get("evidence")
    if type(e) is not dict or e.get("source") != "live" or not all(k in e for k in _RAW):
        return {}
    a, b, at = e.get("quote_at"), e.get("exit_quote_at"), row.get("at")
    review = _age(a, b, at)
    display = (_age(a, b, viewed_at) if _num(viewed_at) and _num(at) and viewed_at >= at else "unknown")
    raw = e.get("quote_status")
    raw = raw if type(raw) is str and len(raw) <= 512 else ""
    full = raw == "verified" and e.get("quote_full") is True
    checked = full and row.get("quote_coverage") is True and row.get("quote_status") == "Two-way quote checked"
    receipt = "checked" if checked else "incomplete" if row.get("quote_coverage") is False else "unknown"
    pct = e.get("impact_pct")
    highest = format(Decimal(str(pct)), "f") if full and _num(pct, 100) else "unknown"
    side, warning = "unknown", "unknown"
    reason = _macro(row)
    risk = "cost" if reason == _COST else "fee_unknown" if reason == "Unknown network fee" else "other" if reason else "unknown"
    over = re.fullmatch(_OVER, reason)
    if over and 1 < Decimal(over[1]) <= 100:
        risk = "impact"
    if full and highest != "unknown":
        warning = "impact" if pct > 1 else "none_reported"
        if (checked and review == "within_60s" and display in ("within_60s", "stale")
                and pct > 1 and risk == "impact" and _bound(row, e)):
            # Compare with the original human-readable impact_text, including
            # its rounding convention. This never sets an approval or veto.
            shown = f"{pct:.2f}" if round(pct, 2) > 1 else str(pct)
            if over[1] == shown:
                side = "sale_inferred"
    elif (e.get("quote_full") is False and receipt == "incomplete"
          and raw == row.get("quote_status") and all(e[k] is None for k in _RAW)):
        side, warning = _at_stage(raw)
        if raw == reason and warning in ("impact", "impact_exit_skipped", "route_and_impact"):
            risk = "impact"
    vetoes = row.get("vetoes")
    other_veto = type(vetoes) is list and "RUG_GUARD" in vetoes
    return dict(receipt=receipt, pair_status="verified" if full else "unconfirmed",
                other_veto="rug_filter" if other_veto else "unreported",
                side=side, risk=risk, warning=warning,
                review_age=review, display_age=display, highest_pct=highest,
                entry_usdc=_cash(e["entry_quote_raw"]) if full else "unknown",
                return_usdc=_cash(e["return_quote_raw"]) if full else "unknown")


def line(row, *, viewed_at=None):
    """Plain-text reference context, never an instruction to act."""
    data = explain(row, viewed_at=viewed_at)
    if not data:
        return ""
    parts = [{"checked": "Both quotes checked", "incomplete": "Coverage incomplete",
              "unknown": "Coverage unknown"}[data["receipt"]] + " at review"]
    if data["pair_status"] == "verified" and data["receipt"] != "checked":
        parts.append("Two prices reported")
    if data["warning"] == "unknown":
        parts.append("Quote issue unclear")
    elif data["warning"] != "none_reported":
        parts.append({"impact": "Impact above 1%", "impact_exit_skipped": "Impact above 1%, sale quote skipped",
                      "route_and_impact": "Route issue and impact above 1%", "route_failure": "Quote stage failed",
                      "unsupported": "Unsupported venue or asset"}[data["warning"]])
    if data["side"] != "unknown":
        parts.append({"buy_observed": "Buy stage reported", "sale_observed": "Sale stage reported",
                      "sale_inferred": "Sale side inferred"}[data["side"]])
    parts.append({"impact": "Impact veto", "fee_unknown": "Network fee unknown",
                  "cost": "Risk Gate flagged a possible cost over 5% before rent", "other": "Other Risk Gate veto",
                  "unknown": "Risk reason unknown"}[data["risk"]])
    if data["other_veto"] == "rug_filter":
        parts.append("Rug Filter veto recorded")
    if data["review_age"] != "within_60s":
        parts.append("Stale at review" if data["review_age"] == "stale" else "Quote timing unconfirmed")
    if data["display_age"] == "stale" and data["review_age"] != "stale":
        parts.append("Stale at display")
    elif data["display_age"] != "within_60s" and data["review_age"] == "within_60s":
        parts.append("Display age unknown")
    return ". ".join(parts) + "."
