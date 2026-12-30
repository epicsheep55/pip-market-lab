"""Presentation-only checks. None of these results are orders or trade approvals."""
from __future__ import annotations

import re
from collections import Counter
from decimal import Decimal, ROUND_DOWN

from agents.strength import MARKET, NAMES, ORIGINAL, REQUIRED, qualified
from core.limits import BALANCE, BUDGET, FIXED, Limits, limits_for
from core.models import AGENTS, APPROVALS, ROLE_NAMES
from core.voting_engine import tally


WALLET_CHECKS = frozenset(("POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER"))
MARKET_THRESHOLD = APPROVALS - len(WALLET_CHECKS)
LEGACY_NAMES = ("SCOUT", "WHALE_TRACKER", "RUG_GUARD", "LIQUIDITY_WARDEN",
                "DEV_WATCHER", "SOCIAL_SENTIMENT", "VOLUME_ANALYST", "TECH_SETUP",
                "MACRO_CHIEF", "POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER")
LEGACY_ONLY = tuple(name for name in LEGACY_NAMES if name not in AGENTS)
COVERAGE = {"x": "X", "tg": "Telegram", "dev": "Creator", "migration": "Migration",
            "quote": "Entry/exit", "volume": "Volume"}
SUMMARY_SOURCES = (*COVERAGE.values(), "Social", "Auxiliary", "Solana mint", "Shrine",
                   "Binance Web3", "Telegram stream", "Telegram groups", "Telegram opt-ins",
                   "Telegram direct", "X connection", "X allowance", "Channel sizes", "Telegram growth",
                   "Scan timing", "X selection", "X timing", "Sniper entry", "Pool search", "Flow search", "Trade samples")
TG_SOURCES = ("Direct opt-ins", "Verified group")
DIRECT_DIAGNOSTICS = ("No direct opt-ins for this mint", "Direct opt-ins warming up (10m)",
                      "Direct mint unavailable")
SNIPER_TRIGGERS = ("Need recent closes", "Outside momentum range", "Below recent average",
                   "Outside support range", "Entry trigger met", "Invalid price history",
                   "Trigger not met", "Not checked")


def market_strategy(row: dict) -> bool:
    """Read the recorded roster, never a user-supplied set of display names."""
    return row.get("roster") == MARKET


def roster_labels(row: dict) -> dict:
    return ROLE_NAMES | NAMES if market_strategy(row) else dict(ROLE_NAMES)


def strategy_matches(status: dict) -> bool:
    """No current entry badge for a scanner and session using different rules."""
    p = status.get("portfolio")
    if not isinstance(p, dict):
        return not market_strategy(status)
    if market_strategy(status):
        return (status.get("paper") is False and p.get("authorized") is True
                and p.get("funded") is True and p.get("entry_strategy") == MARKET)
    return status.get("roster", ORIGINAL) == ORIGINAL and p.get("entry_strategy", ORIGINAL) == ORIGINAL


def market_stamp(row: dict) -> bool:
    cutoff, at = row.get("market_at"), row.get("at")
    return (type(cutoff) in (int, float) and type(at) in (int, float)
            and 0 < cutoff <= at < 100_000_000_000)


def display_source(status: dict, key: str) -> bool:
    """Keep old source diagnostics out of a review that never requested them."""
    return not market_strategy(status) or (
        isinstance(key, str) and key not in ("Auxiliary", "Social", "X", "Creator", "Channel sizes")
        and not key.startswith(("X ", "Telegram")))


def legacy_roles(scan: dict) -> bool:
    """Older records stay readable but cannot qualify as current screens."""
    votes = scan.get("votes")
    return (isinstance(votes, (list, tuple)) and
            any(isinstance(v, dict) and v.get("agent") in LEGACY_ONLY for v in votes))


def current_roles(scan: dict) -> bool:
    """Require all twelve identities for either side of a historical price comparison."""
    votes = scan.get("votes")
    if not isinstance(votes, (list, tuple)) or len(votes) != len(AGENTS):
        return False
    names = {v["agent"] for v in votes if isinstance(v, dict) and isinstance(v.get("agent"), str)}
    return names == set(AGENTS)


def _telegram_summary(label: str, value: str) -> str:
    """Expose bounded counts and fixed bot diagnostics, never raw group fields."""
    if label == "Telegram groups":
        counts = re.fullmatch(r"(0|[1-9][0-9]?) verified discussions · (0|[1-9][0-9]?) (?:linked|enrolled)", value)
        return value if counts and int(counts[2]) <= int(counts[1]) <= 24 else ""
    if label == "Telegram opt-ins":
        count = re.fullmatch(r"(0|[1-9][0-9]{0,3}) accepted in 10 min", value)
        return value if count and int(count[1]) <= 3000 else ""
    if label == "Telegram direct":
        counts = re.fullmatch(r"(0|[1-9][0-9]{0,2}) tracked · (0|[1-9][0-9]{0,3}) accepted in 10 min", value)
        return value if counts and int(counts[1]) <= 128 and int(counts[2]) <= 1000 else ""
    if label == "Channel sizes" and value.startswith(("Bot verified · public sizes and member",
                                                       "Member mode")):
        return value if value in ("Bot verified · public sizes and member opt-ins",
                                  "Member mode or privacy unverified") else ""
    if label == "Telegram stream":
        from data.tg_stream import TELEGRAM_STATUSES

        for prefix in ("Guest Mode · ", "Member mode · "):
            if not value.startswith(prefix):
                continue
            reason = value.removeprefix(prefix)
            if (reason in TELEGRAM_STATUSES or reason == "receiving opt-ins"
                    or (prefix == "Member mode · " and reason == "waiting for group access")
                    or re.fullmatch(r"warming up \([0-9]/10 min\)", reason)):
                return value
            return prefix + "unavailable"
        if value not in TELEGRAM_STATUSES and value not in (
                "collecting authorized posts", "collecting posts unavailable"):
            return ""
    if label == "Telegram":
        # The source report may prefix a token's diagnostic with a completion count.
        reason = re.sub(r"^[0-9]{1,3}/[0-9]{1,3} complete · ", "", value)
        if reason.casefold().lstrip().startswith(("direct ", "no direct ")) and reason not in DIRECT_DIAGNOSTICS:
            return ""
        if reason.startswith("Member mode · "):
            from data.tg_stream import TELEGRAM_STATUSES

            issue = reason.removeprefix("Member mode · ")
            if issue not in TELEGRAM_STATUSES and issue not in ("warming up (10m)", "waiting for group access"):
                return ""
        for detail in ("Bot not a group member", "Group membership unverified"):
            if reason.startswith(detail) and reason != detail:
                return ""
    if re.search(r"@|\d{9,}|-[0-9]{3,}|\b(?:user|chat|wallet|channel|post)[ _-]?id\b", value, re.I):
        return ""
    return value


def source_summary(value, label: str = "", *, limit: int = 300) -> str:
    """Only short explanations belong in the public feed, never credential-bearing URLs."""
    if not isinstance(value, str) or not value or len(value) > limit:
        return ""
    # Keep the X reader's fixed 401 diagnostic useful without accepting an auth header.
    value = value.replace("check bearer token", "check X read access")
    if not value.isprintable() or re.search(
            r"//|\bwww\.|\b[a-z0-9.-]+\.[a-z]{2,}[/?:#]|[a-z0-9_-]{32,}|\bbearer\s"
            r"|\b(?:token|key|secret|password)\s*[:=]", value, re.I):
        return ""
    if label in ("Telegram groups", "Telegram opt-ins", "Telegram direct",
                 "Telegram stream", "Channel sizes", "Telegram"):
        return _telegram_summary(label, value)
    if re.search(r"@|\b(?:user|chat|wallet|channel|post)[ _-]?id\b", value, re.I):
        return ""
    if label == "Telegram growth":
        from data.tg_growth import safe_summary

        return safe_summary(value)
    if label == "Scan timing":
        timing = re.fullmatch(r"(?:0|[1-9][0-9]{0,5})\.[0-9]s elapsed · ([1-9][0-9]{1,2})s target"
                              r" · (?:[0-6] reviews|1 review)", value)
        return value if timing and 30 <= int(timing[1]) <= 300 else ""
    if label == "X timing":
        return value if re.fullmatch(
            r"(?:Early check at eight|Deciding vote)(?: · same recent posts)?", value) else ""
    if label == "X selection":
        sample = re.fullmatch(r"([0-6])/([0-6]) eligible · ([0-6]) veto-free quotes"
                              r" · best (?:[0-9]|10)/10 before social", value)
        # Eligibility precedes the final ballot. A quote may expire between the two.
        return value if sample and max(int(sample[1]), int(sample[3])) <= int(sample[2]) else ""
    if label == "Sniper entry":
        entry = re.fullmatch(r"([0-6])/([0-6]) chart ready · ([0-6]) (routes?) checked", value)
        return value if (entry and max(int(entry[1]), int(entry[3])) <= int(entry[2])
                         and (entry[4] == "routes" or entry[3] == "1")) else ""
    if label == "Pool search":
        field = r"(0|[1-9][0-9]{0,2})"
        pools = re.fullmatch(field + " active · " + field + " direct USDC · "
                             + field + " repeats deferred", value)
        return value if pools and int(pools[2]) <= int(pools[1]) else ""
    if label == "Flow search":
        flow = re.fullmatch(r"(0|[1-9][0-9]{0,2}) buy-side leads · (0|[1-9][0-9]{0,2}) volume surges"
                            r" · ([0-6]) selected", value)
        return value if flow and int(flow[3]) <= int(flow[2]) <= int(flow[1]) <= 300 else ""
    if label == "Trade samples":
        checks = re.fullmatch(r"([0-6])/([0-6]) with a recent sale · primary limited for ([0-6])"
                              r" · backup data for ([0-6])", value)
        return value if checks and max(int(checks[1]), int(checks[3]), int(checks[4])) <= int(checks[2]) else ""
    return value.strip()


def source_text(label, value):
    """Use the same feed privacy filter in the CLI, snapshot and browser."""
    return source_summary(value, label) or "Details unavailable"


def diagnostic(value, agent=None) -> str:
    """Protect copied feed details on display, without changing the stored ballot."""
    if not isinstance(value, str) or not value:
        return ""
    if len(value) > 512:
        return "Details unavailable"
    # Ballot reasons may contain up to 512 characters. Check the text that
    # would actually be rendered, including after removing control characters.
    label = "Telegram" if agent == "TG_SCANNER" else ""
    text = "".join(c for c in value if c.isprintable())
    return source_summary(text, label, limit=512) or "Details unavailable"


def review_context(scan: dict) -> dict:
    """These display fields cannot create a vote or raise a coverage flag."""
    result = {}
    for key in ("market_context", "tg_public_status", "quote_check"):
        detail = source_summary(scan.get(key))
        if detail and not re.search(
                r"@|\d{13,}|\b(?:user|chat|wallet|channel|post)[ _-]?id\b", detail, re.I):
            result[key] = detail
    if "tg_members" in scan:
        members = scan["tg_members"]
        result["tg_members"] = members if type(members) is int and 0 <= members < 2**31 else None
    if scan.get("tg_source") in TG_SOURCES:
        result["tg_source"] = scan["tg_source"]
        stats = scan.get("tg_window")
        if (scan["tg_source"] == "Direct opt-ins" and type(stats) is dict
                and set(stats) == {"seconds", "previous", "current"}
                and all(type(value) is int and value >= 0 for value in stats.values())
                and stats["seconds"] <= 600 and stats["previous"] + stats["current"] <= 1_000
                and (stats["seconds"] > 300 or not stats["previous"])
                and (stats["seconds"] or not stats["current"])):
            result["tg_window"] = dict(stats)
    if "tg_growth" in scan:
        from data.tg_growth import safe_detail

        growth = safe_detail(scan["tg_growth"])
        if growth:
            result["tg_growth"] = growth
    if scan.get("sniper_trigger") in SNIPER_TRIGGERS:
        result["sniper_trigger"] = scan["sniper_trigger"]
    if market_strategy(scan):
        return {k: v for k, v in result.items() if not k.startswith("tg_")}
    return result


def context_line(context: dict) -> str:
    parts = []
    if context.get("tg_source") in TG_SOURCES:
        parts.append("TG Scanner · " + context["tg_source"])
    if context.get("tg_members") is not None:
        parts.append(f"{context['tg_members']:,} Telegram members")
    elif context.get("tg_public_status"):
        parts.append("Telegram · " + context["tg_public_status"])
    if context.get("market_context"):
        parts.append(context["market_context"])
    return " · ".join(parts)


def coverage_rows(scan: dict) -> list[tuple[str, bool, str]]:
    """Return coverage separately from a positive vote or a public profile link."""
    rows = []
    for source, label in COVERAGE.items():
        if market_strategy(scan) and source in ("x", "tg", "dev"):
            continue
        key = source + "_coverage"
        detail = source_summary(scan.get(source + "_status"), label)
        if key in scan or detail:
            rows.append((label, scan.get(key) is True, detail))
    if (not market_strategy(scan) and "social_coverage" in scan and not any(
            key in scan for key in ("x_coverage", "tg_coverage", "x_status", "tg_status"))):
        rows.append(("Social", scan["social_coverage"] is True, ""))
    return rows


def prior_budget(portfolio: dict) -> bool:
    """Flag an old spending limit without treating profits as overspending."""
    budget = portfolio.get("budget", float(BUDGET))
    capital = portfolio.get("capital")
    return (portfolio.get("prior_budget") is True or type(budget) not in (int, float)
            or budget != float(BUDGET)
            or (type(capital) in (int, float) and capital > float(BUDGET)))


def risk_profile(portfolio: dict | None) -> Limits | None:
    """Read the local account's validated profile. Never guess a missing net principal."""
    if not isinstance(portfolio, dict) or prior_budget(portfolio) or portfolio.get("risk_unverified"):
        return None
    try:
        profile = limits_for(portfolio)
    except (ValueError, ArithmeticError):
        return None
    if profile.mode == FIXED:
        capital = portfolio.get("capital")
        if portfolio.get("funded") is True and "capital" in portfolio and (
                type(capital) not in (int, float) or not float(profile.floor) <= capital <= float(BUDGET)):
            return None
    return profile


def browser_limits(profile: Limits | None) -> dict:
    if profile is None:
        return {}
    return {"budget": float(BUDGET), "floor": float(profile.floor),
            "min_entry": float(profile.min_entry), "max_entry": float(profile.max_entry)}


def entry_cap(portfolio: dict, profile: Limits | None) -> Decimal | None:
    """Display a conservative whole-cent ceiling, including costs, at the reported mark."""
    value = portfolio.get("equity")
    if (not profile or portfolio.get("funded") is not True or not portfolio.get("wallet")
            or type(value) not in (float, int) or not 0 <= value < 1e70):
        return None
    return min(profile.max_entry, Decimal(str(value)) / 10).quantize(Decimal(".01"), rounding=ROUND_DOWN)


def market_screen(scan: dict) -> dict:
    """Show actual non-wallet votes, with the original veto and fault semantics.

    Seven positives are necessary to reach ten if all three wallet checks agree.
    Never turn a hypothetical wallet vote into a real one or trust cached totals.
    """
    result = {"yes": None, "threshold": MARKET_THRESHOLD, "met": False,
              "vetoes": [], "reason": "Incomplete ballot"}
    if not isinstance(scan, dict) or scan.get("source") != "live":
        return result
    if legacy_roles(scan):
        result["reason"] = "Earlier role set"
        return result
    if scan.get("roster", ORIGINAL) not in (ORIGINAL, MARKET):
        result["reason"] = "Unverified role set"
        return result
    votes, faults = scan.get("votes"), scan.get("faults", [])
    if not isinstance(votes, (list, tuple)) or len(votes) != len(AGENTS):
        return result
    decision = tally(votes)
    if decision.faults:
        return result
    yes = sum(v["vote"] == "YES" for v in decision.votes if v["agent"] not in WALLET_CHECKS)
    result.update(yes=yes, vetoes=list(decision.vetoes))
    vetoes = scan.get("vetoes", decision.vetoes)
    if (type(scan.get("yes")) is not int or scan["yes"] != decision.yes
            or not isinstance(vetoes, (list, tuple)) or tuple(vetoes) != decision.vetoes):
        result["reason"] = "Inconsistent ballot"
    elif not isinstance(faults, (list, tuple)) or faults:
        result["reason"] = "Agent fault"
    elif market_strategy(scan) and (not market_stamp(scan) or scan.get("approved") is not qualified(decision)):
        result["reason"] = "Inconsistent ballot"
    elif decision.vetoes:
        result["reason"] = "Veto"
    elif market_strategy(scan) and any(
            v["agent"] in REQUIRED - WALLET_CHECKS and v["vote"] != "YES" for v in decision.votes):
        result["reason"] = "Required market check failed"
    elif yes < MARKET_THRESHOLD:
        result["reason"] = "Below market threshold"
    else:
        result.update(met=True, reason="Market threshold met")
    return result


def positive_pid(pid) -> bool:
    return type(pid) is int and pid > 0


def wallet_label(value) -> str:
    """Only the local wallet terminal should show a full deposit address."""
    if not isinstance(value, str) or not value:
        return ""
    return value[:6] + "…" + value[-5:] if len(value) > 15 else "On file"


def trading_result(portfolio: dict) -> float | None:
    """Use execution accounting when available. Never alter marked equity."""
    def amount(key):
        value = portfolio.get(key)
        return Decimal(str(value)) if type(value) in (int, float) and -1e70 < value < 1e70 else None

    if not portfolio.get("wallet") or portfolio.get("funded") is False or amount("equity") is None:
        return None
    if "trading_pnl" in portfolio:
        pnl = amount("trading_pnl")
        return float(pnl) if pnl is not None else None
    # Older account snapshots can predate the explicit trading-result field.
    debit, capital = amount("external_debits_usd"), amount("capital")
    if "external_debits_usd" in portfolio:
        if debit is None or debit < 0 or capital is None or capital <= 0:
            return None
        return float(amount("equity") - capital + debit)
    realized, unrealized = amount("realized"), amount("unrealized")
    return None if None in (realized, unrealized) else float(realized + unrealized)


def fresh(stamp, now: float, limit: float = 30) -> bool:
    return (type(stamp) in (int, float) and stamp > 0
            and now - limit <= stamp <= now + 5)


def guarded(supervisor: dict) -> bool:
    return "guardian_pid" in supervisor or "guardian_id" in supervisor


def guardian_matches(supervisor: dict, guardian: dict, now: float) -> bool:
    """Check both sides of the guardian→supervisor link and its generation."""
    gpid, spid = guardian.get("pid"), supervisor.get("pid")
    if ("guardian_id" in supervisor or "guardian_id" in guardian) and (
            not isinstance(supervisor.get("guardian_id"), str)
            or not supervisor["guardian_id"]
            or supervisor["guardian_id"] != guardian.get("guardian_id")):
        return False
    return (guardian.get("state") == "running" and fresh(guardian.get("at"), now)
            and positive_pid(gpid) and positive_pid(spid) and gpid != spid
            and positive_pid(supervisor.get("guardian_pid")) and supervisor["guardian_pid"] == gpid
            and positive_pid(guardian.get("supervisor_pid")) and guardian["supervisor_pid"] == spid)


def linked(status: dict, supervisor: dict, guardian: dict, now: float) -> bool:
    """A cached reply from a previous scanner cannot establish current liveness."""
    if status.get("paper") is False:
        interval = status.get("interval", 60)
        if (type(interval) not in (float, int) or not 0 < interval < 86400
                or not fresh(status.get("at"), now, interval + 65)
                or status.get("phase") in ("stopped", "error")):
            return False
    if guarded(supervisor) and (not isinstance(status.get("run_id"), str)
                                or not status.get("run_id") or not positive_pid(status.get("pid"))
                                or not positive_pid(supervisor.get("worker_pid"))):
        return False
    return (supervisor.get("state") == "running" and fresh(supervisor.get("at"), now)
            and status.get("run_id") == supervisor.get("run_id")
            and ("worker_pid" not in supervisor or "pid" not in status
                 or positive_pid(status.get("pid")) and supervisor["worker_pid"] == status["pid"])
            and (not guarded(supervisor) or guardian_matches(supervisor, guardian, now)))


def duplicate_pids(workers: dict) -> set[int]:
    counts = Counter(row["pid"] for name in AGENTS
                     if isinstance(row := workers.get(name), dict) and positive_pid(row.get("pid")))
    return {pid for pid, count in counts.items() if count > 1}


def protective_policy(portfolio: dict) -> bool:
    return portfolio.get("halt_policy") == "protective_stops"


def unverified_session(portfolio: dict, linked_now: bool, now: float) -> bool:
    """An old authorization can still matter, but it is not proof of current swaps."""
    return portfolio.get("authorized") is True and (
        not linked_now or portfolio.get("connected") is not True or not fresh(portfolio.get("as_of"), now))


def entry_flags_clear(portfolio: dict) -> bool:
    """Check the original flags before the display projection drops malformed values."""
    halt = portfolio.get("halt_until", 0)
    positions = portfolio.get("positions", [])
    return (type(halt) in (int, float) and halt == 0
            and portfolio.get("protective_stops_active", False) is False
            and portfolio.get("pending", False) is False
            and portfolio.get("stale", []) == []
            and isinstance(positions, list) and len(positions) <= 3
            and all(isinstance(p, dict) and p.get("stale", False) is False for p in positions))


def entry_session(portfolio: dict, now: float) -> bool:
    """Conflicting wallet or drawdown evidence cannot support a current entry badge."""
    value = portfolio.get("equity")
    profile = risk_profile(portfolio)
    if not profile:
        return False
    if profile.mode == BALANCE:
        cap = entry_cap(portfolio, profile)
        if (cap is None or cap < profile.min_entry or portfolio.get("pending") is not False
                or portfolio.get("authorized") is not True or portfolio.get("connected") is not True
                or not fresh(portfolio.get("as_of"), now)):
            return False
    return (portfolio.get("armed") is True
            and bool(wallet_label(portfolio.get("wallet")))
            and type(value) in (int, float) and 0 < value < 1e70 and value >= float(profile.floor)
            and entry_flags_clear(portfolio)
            and all(portfolio.get(field, True) is True for field in ("funded", "authorized", "connected"))
            and ("as_of" not in portfolio or fresh(portfolio["as_of"], now)))


def stops_active(portfolio: dict, now: float) -> bool:
    profile = risk_profile(portfolio)
    return (profile is not None and profile.mode == FIXED and protective_policy(portfolio)
            and portfolio.get("protective_stops_active") is True
            and portfolio.get("authorized") is True and portfolio.get("connected") is True
            and portfolio.get("pending") is False and portfolio.get("armed") is False
            and portfolio.get("funded") is True and type(portfolio.get("halt_until")) in (float, int)
            and portfolio["halt_until"] > 0
            and fresh(portfolio.get("as_of"), now))
