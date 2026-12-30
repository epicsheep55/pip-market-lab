"""Minimal read-only status for Codex and the local health command.

Never return wallet addresses, balances, transactions, arbitrary feed strings,
file paths or exception text. A ready worker and a worker with votes differ.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from agents.strength import MARKET, ORIGINAL, qualified
from core.models import AGENTS
from core.quote_monitor import validated_monitor
from core.storage import read
from core.voting_engine import tally
from core.workers import healthy, live_count


def _integer(value):
    return value if type(value) is int and 0 <= value < 2**63 else 0


def _fresh(at, now, limit):
    return type(at) in (int, float) and 0 < at < 10**11 and -2 <= now - at <= limit


def _jupiter_marks(label):
    """Parse only the public price reader's positive n/d summary (at most ten IDs)."""
    if type(label) is not str:
        return False, False
    match = re.fullmatch(r"([1-9]|10)/([1-9]|10) USD marks( · two-way quote)?", label)
    if not match or int(match[1]) > int(match[2]):
        return False, False
    return True, bool(match[3])


def _quote_state(status, now, current, recent, available, legacy_label):
    """Describe the last published check. Never infer provider availability or an approval."""
    if not current or not status.get("at"):
        return "pending"
    # A replacement keeps the prior time but publishes no prior rows or monitor.
    if (status.get("phase") == "scanning" and status.get("scans") == []
            and status.get("sources") == {} and "quote_monitor" not in status):
        return "pending"
    if not recent:
        return "stale"
    if status["at"] > now:
        return "invalid"
    scans = status.get("scans")
    if "quote_monitor" in status:
        monitor = validated_monitor(status)
        if not monitor:
            return "invalid"
        if monitor["complete"]:
            return "recent" if monitor["fresh_until"] >= now else "expired"
        if monitor["requested"]:
            return "failed"
        if not monitor["skipped"]:
            return "no_candidates"
        if scans and all(row.get("quote_status") == "Quote skipped after a failed safety check"
                         for row in scans):
            return "safety_skipped"
        return "skipped"

    # Older reports have no leg expiry. Accept only the exact legacy summary on
    # a timely live batch with no per-row disposition that could contradict it.
    if available and legacy_label and _integer(status.get("cycle")) and _fresh(status["at"], now, 60):
        if all(isinstance(row, dict) and row.get("source") == "live"
               and _integer(row.get("cycle")) == status["cycle"]
               and "quote_coverage" not in row and "quote_status" not in row
               and _fresh(row.get("at"), now, 60) and row["at"] <= status["at"]
               for row in scans):
            return "legacy_recent"
    return "legacy_unverified"


def _review_with_current_workers(status, workers):
    """A voter can return during scanning, ahead of its first published batch."""
    newest = max(workers[name].get("started_at", 0) for name in AGENTS)
    cycle = _integer(status.get("cycle"))
    return bool(cycle and any(
        isinstance(row, dict) and row.get("source") == "live"
        and _integer(row.get("cycle")) == cycle and type(row.get("at")) in (int, float)
        and 0 < row["at"] <= status["at"] and newest <= row["at"]
        for row in status["scans"]))


def _timing(state, status, now):
    pulse = read(state / "supervisor.json")
    guard = read(state / "guardian.json")
    gpid, spid, cpid = (_integer(obj.get("pid")) for obj in (guard, pulse, status))
    linked = bool(gpid and spid and cpid and len({gpid, spid, cpid}) == 3 and
                  pulse.get("guardian_pid") == gpid and guard.get("supervisor_pid") == spid and
                  pulse.get("worker_pid") == cpid and guard.get("guardian_id") and
                  guard["guardian_id"] == pulse.get("guardian_id") and
                  status.get("run_id") and status["run_id"] == pulse.get("run_id"))
    supervisor = pulse.get("state") == "running" and _fresh(pulse.get("at"), now, 10)
    guardian = guard.get("state") == "running" and _fresh(guard.get("at"), now, 10)
    current = bool(linked and guardian and supervisor and not (state / "STOP").exists()
                   and status.get("phase") in ("watching", "scanning")
                   and status.get("paper") is False and status.get("mode") == "live")
    return current, bool(guardian), bool(supervisor), guard, pulse


def _returned(workers, now, limit):
    """Attribute each ballot to the still-running process that returned it."""
    if not isinstance(workers, dict):
        return {}
    cast = {}
    for name in AGENTS:
        row = workers.get(name)
        if (healthy(row, now) and _integer(row.get("last_pid")) == row["pid"]
                and _integer(row.get("ballots")) and row.get("last_vote") in ("YES", "NO")
                and row.get("last_source") == "live" and _fresh(row.get("last_at"), now, limit)):
            started = row.get("started_at", 0)
            if type(started) in (int, float) and 0 <= started <= row["last_at"]:
                cast[name] = row["pid"]
    return cast


def health(state: Path, now=None):
    now = time.time() if now is None else now
    status = read(state / "status.json")
    current, guardian, supervisor, guard, pulse = _timing(state, status, now)
    workers = status.get("workers")
    workers = workers if isinstance(workers, dict) and current else {}
    live = live_count(workers, now)
    last = status.get("at")
    limit = min(420, max(30, _integer(status.get("interval"))) + 105)
    recent = _fresh(last, now, limit)
    scans = status.get("scans")
    counts = status.get("totals", {})
    counts = counts if isinstance(counts, dict) else {}
    cast = _returned(workers, now, limit)
    returned_count = len(set(cast.values()))
    available = bool(current and recent and isinstance(scans, list) and scans and
                     not status.get("feed_outages") and not status.get("risk_outage")
                     and not status.get("fault_streak"))
    out = {"checked_at": int(now), "guardian_fresh": guardian, "supervisor_fresh": supervisor,
           "connected": current, "workers_online": live, "workers_with_recent_ballots": returned_count,
           "without_recent_ballot": [name for name in AGENTS if name not in cast],
           "guardian_restarts": _integer(guard.get("restarts")), "scanner_restarts": _integer(pulse.get("restarts")),
           "worker_restarts": _integer(pulse.get("voter_restarts")),
           "review_count": _integer(counts.get("scans")), "veto_count": _integer(counts.get("vetoes")),
           "approval_count": _integer(counts.get("approved")), "last_scan_utc_epoch": int(last) if recent else None,
           "recent_market_batch": available,
           "healthy": bool(available and live == returned_count == 12
                           and _review_with_current_workers(status, workers)),
           "mode": "watch-only" if (state / "DISARM").exists() else "check local wallet window",
           "meaning": "Scanner health only. No wallet readiness or trading authority."}
    sources = status.get("sources", {})
    if not isinstance(sources, dict) or not current or not recent:
        sources = {}
    label = str(sources.get("GMGN", "")).split(" / ")[0].split(" · ")[0]
    out["gmgn"] = label if label in (
        "off", "ready", "query key needed", "invalid query key", "invalid minute cap",
        "sampled", "partial", "rate limited", "local minute cap", "timeout",
        "provider unavailable", "access denied", "missing creator") else "unconfirmed"
    marks, legacy_label = _jupiter_marks(sources.get("Jupiter"))
    quote_state = _quote_state(status, now, current, recent, available, legacy_label)
    out["jupiter_recent_prices"] = marks and last <= now
    out["jupiter_quote_state"] = quote_state
    out["jupiter_recent_quotes"] = quote_state in ("recent", "legacy_recent")
    return out


def ballots(state: Path, now=None):
    """Only aggregate votes and public mint IDs. Never copy raw narrative fields."""
    from data.market_checks import mint_address
    now = time.time() if now is None else now
    status = read(state / "status.json")
    current = _timing(state, status, now)[0]
    rows = status.get("scans")
    workers = status.get("workers")
    if (not current or not _fresh(status.get("at"), now, 120) or not isinstance(rows, list)
            or len(rows) > 6 or len(set(_returned(workers, now, 120).values())) != 12):
        return {"current": False, "reviews": []}
    newest_process = max(workers[name].get("started_at", 0) for name in AGENTS)
    reviews = []
    for row in rows:
        if (not isinstance(row, dict) or row.get("source") != "live" or not mint_address(row.get("mint"))
                or row.get("cycle") != status.get("cycle") or not _fresh(row.get("at"), now, 120)
                or row["at"] < newest_process
                or not isinstance(row.get("votes"), list) or len(row["votes"]) != 12):
            continue
        roster = status.get("roster", ORIGINAL)
        if roster not in (ORIGINAL, MARKET) or row.get("roster", ORIGINAL) != roster:
            continue
        d = tally(row["votes"])
        errors = bool(row.get("faults") or d.faults or row.get("yes") != d.yes)
        if roster == MARKET:
            roles = {"X_SENTIMENT": "PRICE_STRENGTH", "TG_SCANNER": "POOL_STABILITY",
                     "DEV_WATCHER": "HOLDER_STABILITY"}
            reviews.append({"mint": row["mint"], "roster": MARKET, "yes": d.yes,
                            "vetoes": list(d.vetoes), "faults": errors,
                            "approved": qualified(d) and not errors and row.get("approved") is True,
                            "ballots": {roles.get(v["agent"], v["agent"]): v["vote"] for v in d.votes},
                            **{f"{key}_sample": row.get(f"{key}_coverage") is True
                               for key in ("migration", "quote", "volume")}})
            continue
        reviews.append({"mint": row["mint"], "yes": d.yes, "vetoes": list(d.vetoes),
                        "faults": errors, "approved": d.approved and not errors and row.get("approved") is True,
                        "ballots": {v["agent"]: v["vote"] for v in d.votes},
                        "creator_sample": row.get("dev_coverage") is True,
                        **{f"{key}_sample": row.get(f"{key}_coverage") is True
                           for key in ("x", "tg", "migration", "quote", "volume")},
                        "social_sample": row.get("social_coverage") is True})
    return {"current": bool(reviews), "reviews": reviews}
