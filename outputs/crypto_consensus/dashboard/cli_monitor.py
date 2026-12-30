"""Read-only terminal for worker snapshots. No access to funds or execution code."""
from __future__ import annotations

import json
import math
import textwrap
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from rich.cells import set_cell_size
from rich.console import Console, Group
from rich.live import Live
from rich.text import Text

from core.limits import BALANCE, BUDGET
from core.models import AGENTS, APPROVALS, ROLE_NAMES, VETOES
from dashboard.health import (
    LEGACY_NAMES, context_line, coverage_rows, diagnostic, duplicate_pids, entry_cap, entry_session,
    guarded, guardian_matches, legacy_roles, linked, market_screen, prior_budget,
    protective_policy, review_context, risk_profile, source_text, stops_active,
    trading_result, unverified_session, display_source, roster_labels, strategy_matches, market_strategy,
)


ACCENT = "bold #65dbef"
POS = "bold #61dba4"
NEG = "bold #ff818b"
WARN = "bold #ffca6a"
SUB = "#94aabd"
HEAD = "bold #e6f6ff on #143044"
BAR = "#adc9dc on #122333"


def _text(value, fallback: str = "-") -> str:
    """Keep untrusted token symbols and wire errors on a single literal line."""
    if not isinstance(value, (str, int, float)):
        return fallback
    raw = str(value)[:512]
    safe = "".join(" " if unicodedata.category(c)[0] == "C" else c for c in raw)
    return " ".join(safe.split()) or fallback


def _number(value, default=None):
    if isinstance(value, (float, int)) and not isinstance(value, bool):
        try:
            if math.isfinite(value):
                return value
        except OverflowError:
            pass
    return default


def _usd(value, *, signed=False) -> str:
    value = _number(value)
    if value is None:
        return "-"
    prefix = "-" if value < 0 else "+" if signed and value > 0 else ""
    return f"{prefix}${abs(value):,.2f}"


def _price(value) -> str:
    value = _number(value, 0)
    if value <= 0:
        return "-"
    if value < 0.000001:
        return f"${value:.4g}"
    return "$" + f"{value:,.9f}".rstrip("0").rstrip(".")


def _pnl(value) -> tuple[str, str]:
    n = _number(value, 0)
    return _usd(value, signed=True), POS if n > 0 else NEG if n < 0 else "bold"


def _utc(timestamp) -> str:
    try:
        return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%H:%M:%S")
    except (OverflowError, OSError, ValueError, TypeError):
        return "--:--:--"


def _duration(seconds: float) -> str:
    s = max(0, math.ceil(seconds))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s//60}m {s%60:02}s"
    return f"{s//3600}h {s//60%60:02}m"


def _objects(value) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, (list, tuple)) else []


def _strings(value) -> list[str]:
    return [_text(v) for v in value] if isinstance(value, (list, tuple)) else []


def _mapping(value) -> dict:
    return value if isinstance(value, dict) else {}


def _short(mint) -> str:
    clean = _text(mint)
    return clean if len(clean) < 13 else clean[:5] + "..." + clean[-4:]


def _sparkline(values: list[float]) -> str:
    """Last observations, scaled to the displayed range of equity marks."""
    bars = "▁▂▃▄▅▆▇█"
    lo, hi = min(values), max(values)
    if hi == lo or not math.isfinite(hi - lo):
        return "─" * len(values)
    return "".join(bars[round((v - lo) / (hi - lo) * 7)] for v in values)


def _worker_health(workers: dict, now: float, verified=True) -> dict[str, tuple[str, str, bool]]:
    """Keep process liveness independent of the last completed vote card."""
    health = {}
    repeated = duplicate_pids(workers)
    for name in AGENTS:
        worker = _mapping(workers.get(name))
        pid = worker.get("pid")
        pid = str(pid) if type(pid) is int and pid > 0 else "-"
        state = worker.get("state")
        stamp = _number(worker.get("heartbeat"), 0)
        up = False
        if state in ("ready", "voting"):
            if pid == "-":
                state = "no PID"
            elif int(pid) in repeated:
                state = "PID clash"
            elif not verified:
                state = "unverified"
            elif stamp <= 0 or not -5 <= now - stamp <= 8:
                state = "stale"
            else:
                up = True
        elif state not in ("starting", "restarting", "offline", "stopped"):
            state = "unknown"
        health[name] = (pid, state.upper(), up)
    return health


def render(status: dict, width: int = 110, height: int = 38, now: float | None = None) -> Group:
    """Render a 24-line compact view, adding detail when extra rows are available."""
    now = time.time() if now is None else now
    # Legacy Windows terminals reserve one cell for the cursor.
    cols = min(max(1, width - 1), 300)
    wide = cols >= 96
    extra = max(0, min(height, 80) - 24)
    rows = []

    def row(*parts, right: tuple[str, str] | None = None, base: str = ""):
        line = Text.assemble(*parts, style=base, no_wrap=True, overflow="ellipsis")
        if right is not None:
            tail = Text(*right)
            line.truncate(max(0, cols - tail.cell_len - 1), overflow="ellipsis")
            line.append(" " * max(1, cols - line.cell_len - tail.cell_len)).append(tail)
        line.truncate(cols, overflow="ellipsis", pad=bool(base))
        rows.append(line)

    status = _mapping(status)
    p = _mapping(status.get("portfolio"))
    real = status.get("paper") is False
    sup, guardian = _mapping(status.get("supervisor")), _mapping(status.get("guardian"))
    old = real and prior_budget(p)
    profile = risk_profile(p if real else {})
    balance = profile is not None and profile.mode == BALANCE
    cap = entry_cap(p, profile) if real else None
    verified = profile is not None and linked(status, sup, guardian, now)
    verify_session = real and (unverified_session(p, verified, now) or not strategy_matches(status))
    armed = real and verified and strategy_matches(status) and entry_session(p, now)
    stops = real and verified and stops_active(p, now)
    wallet = _text(p.get("wallet"), "")
    if wallet and len(wallet) < 13:
        wallet = "On file"
    budget = _usd(float(BUDGET))
    account_message = ("Prior budget. Check the signer locally." if old else
                       "Check the signer locally." if not profile or verify_session else _text(diagnostic(p.get("message")), ""))
    disconnected = real and not wallet
    workers = _mapping(status.get("workers"))
    health = _worker_health(workers, now, verified) if "workers" in status else {}
    worker_badge = None
    if health:
        up = sum(active for _, _, active in health.values())
        complete = up == len(AGENTS)
        worker_badge = (f"Workers {up}/{len(AGENTS)}  {'HEALTHY' if complete else 'DEGRADED'} ",
                        POS if complete else NEG)
    totals = _mapping(status.get("totals"))
    scans = _objects(status.get("scans"))
    positions = _objects(p.get("positions"))
    history = _objects(p.get("history"))
    curve = [n for pt in _objects(p.get("equity_curve"))
             if (n := _number(pt.get("equity"))) is not None]
    events = [diagnostic(x) for x in _strings(status.get("events"))]
    stale = _strings(p.get("stale"))
    mode = _text(status.get("mode"), "unknown")
    if real:
        # Simulation records must never be attributed to a mainnet account.
        def live_record(record):
            return (record.get("source") != "mock" and record.get("mode") != "mock"
                    and record.get("paper") is not True)

        scans = [] if not profile else [s for s in scans if live_record(s)]
        positions = [] if disconnected else [x for x in positions if live_record(x)]
        history = [] if disconnected else [x for x in history if live_record(x)]
        if disconnected:
            stale, curve = [], []
    cycle = _number(status.get("cycle"), 0)
    phase = _text(status.get("phase"), "waiting").upper()
    timestamp = _number(status.get("at"))
    age = now - timestamp if timestamp is not None else None
    interval = max(1, _number(status.get("interval"), 60))
    late = age is not None and (age > max(60, interval + 45) or age < -5)

    # Rotate the complete vote card as one unit. Never mix two candidates' votes.
    slot = int(max(0, age or 0) // 6) % len(scans) if scans else 0
    scan = scans[slot] if scans else {}
    source = _text(scan.get("source"), mode)
    feed = "MOCK FALLBACK" if mode == "live" and source == "mock" else mode.upper() + " FEED"
    if market_strategy(status):
        feed = "STRENGTH AND POOL STABILITY"
    if old:
        banner = (" PRIOR BUDGET · VERIFY SIGNER ", "bold #280716 on #ff818b")
    elif not profile:
        banner = (" RISK PROFILE UNVERIFIED ", "bold #280716 on #ff818b")
    elif verify_session:
        banner = (" SESSION UNVERIFIED ", "bold #280716 on #ff818b")
    elif stops:
        banner = (" PROTECTIVE STOPS ONLY ", "bold #280716 on #ff818b")
    elif armed:
        banner = (" AUTOMATIC SWAPS · MAINNET ", "bold #280716 on #ff818b")
    elif real and p.get("authorized"):
        banner = (" AUTO AUTHORIZED · WAITING ", "bold #280716 on #ff818b")
    elif real:
        banner = (" REAL MARKET / WATCH ONLY ", "bold #2c2304 on #ffca6a")
    else:
        banner = (" SOLANA  /  PAPER ", "bold #082433 on #65dbef")
    row(banner,
        ("  " + feed, ACCENT if source == mode == "live" else WARN),
        ("  " + phase, NEG if phase in {"ERROR", "STOPPED"} else "bold"),
        right=(f"Scan #{cycle}   {_utc(now)} UTC ", "bold"), base=HEAD)
    equity = None if disconnected else _number(p.get("equity"))
    unavailable = real and equity is None and (disconnected or _number(p.get("cash")) is None)
    gap = "   " if wide else "  "
    if unavailable:
        row((" Wallet not connected" if disconnected else " Wallet " + _short(wallet), WARN),
            ("   Balances unavailable", SUB), right=(f"Spending limit {budget} ", ACCENT))
    else:
        # A spending limit is not a mainnet cost basis.
        if real:
            debit = _number(p.get("external_debits_usd"))
            net = trading_result(p)
            row((" Equity ", SUB), (_usd(equity), "bold"),
                ("   Trading PnL ", SUB), _pnl(net) if net is not None else ("-", SUB),
                ("   External debits ", SUB) if debit is not None and debit > 0 else "",
                (_usd(debit), WARN) if debit is not None and debit > 0 else "",
                right=(f"{len(positions)}/3 held ", ACCENT))
            if extra:
                row((" Cash ", SUB), (_usd(p.get("cash_usd", p.get("cash"))), "bold"),
                    (gap + "Unrealized ", SUB), _pnl(p.get("unrealized")),
                    (gap + "Realized ", SUB), _pnl(p.get("realized")))
                extra -= 1
        else:
            net = equity - float(BUDGET) if equity is not None else None
            row((" Equity ", SUB), (_usd(equity), "bold"), ("   Cash ", SUB),
                (_usd(p.get("cash_usd", p.get("cash"))), "bold"), (gap + "Unrealized ", SUB), _pnl(p.get("unrealized")),
                (gap + "Realized ", SUB), _pnl(p.get("realized")),
                ("   Net ", SUB) if wide and net is not None else "",
                _pnl(net) if wide and net is not None else "", right=(f"{len(positions)}/3 held ", ACCENT))

    halt = _number(p.get("halt_until"), 0)
    halt_text = ("ENTRIES HALTED" if stops else "HALT · stops unverified" if real and protective_policy(p)
                 else "HALT · all swaps")
    if old:
        risk = (" Prior budget · session unverified", NEG)
    elif not profile:
        risk = (" Verify wallet risk limits", NEG)
    elif verify_session:
        risk = (" Last known data · check signer", NEG)
    elif halt > now:
        risk = (f" {halt_text}  {_duration(halt - now)} left", NEG)
    elif halt or (profile.floor and equity is not None and equity < float(profile.floor)
                  and (not real or p.get("funded") is not False)):
        risk = (f" {halt_text}  Awaiting recheck", NEG)
    elif real and positions and not armed and not p.get("authorized"):
        risk = (" Swaps disabled · NO AUTOMATIC EXITS", NEG)
    elif balance and cap is not None and cap < profile.min_entry:
        risk = (" Below entry minimum", WARN)
    elif real and p.get("authorized") and not armed:
        risk = (" Waiting for checks", WARN)
    elif real and any(_mapping(status.get("sources")).get(sym) == "Binance USDC"
                      for sym in ("SOL", "BTC")):
        risk = (" Binance reference · Entries blocked" if armed else " Swaps disabled · Binance reference", WARN)
    elif real and not armed:
        risk = (" Swaps disabled", WARN)
    elif not p or equity is None:
        risk = (" Risk pending", WARN)
    elif balance:
        risk = (f" Cap ${cap}", WARN)
    else:
        risk = (f" ${profile.floor} floor  Armed", POS)
    if balance:
        risk = (" NO PAUSE ·" + risk[0], NEG)
    if age is None:
        timing = ("Waiting for worker ", WARN)
    elif late:
        timing = ("STALE  " + (_duration(age) + " ago " if age > 0 else "Clock mismatch "), NEG)
    else:
        next_scan = f"   Next {_duration(interval - age)}" if phase == "WATCHING" else ""
        timing = (f"Updated {_duration(age)} ago{next_scan} ", SUB)
    more_account = real and extra and (not unavailable or account_message)
    row(risk, (f"   {len(stale)} stale mark{'s' if len(stale) != 1 else ''}", WARN) if stale else "",
        (f"   Limit {budget}", ACCENT) if real and not unavailable and not more_account else "",
        ("   " + account_message, SUB) if real and not more_account else "", right=timing)
    if more_account:
        row((" " if unavailable else " Wallet " + _short(wallet) + "   ", SUB),
            (account_message, WARN if not armed else SUB),
            right=(f"Spending limit {budget} ", ACCENT) if not unavailable else None)
        extra -= 1
    if extra and real and profile:
        if not p.get("funded") and not p.get("authorized") and not p.get("armed") and not halt:
            row((" Net balance or fixed · Set locally", SUB), ("  10% max  3 positions", WARN))
        else:
            row((f" ${profile.min_entry}–${profile.max_entry} incl. costs", SUB),
                ("  10% max  3 positions  Entire wallet at risk" if balance else
                 f"  10% max  3 positions  24h halt below ${profile.floor}", NEG if balance else WARN))
        extra -= 1
    if sup:
        state = _text(sup.get("state")).upper()
        heartbeat = _number(sup.get("at"))
        delay = now - heartbeat if heartbeat is not None else None
        healthy = state == "RUNNING" and delay is not None and -5 <= delay <= 30
        beat = _duration(delay) if delay is not None and delay >= 0 else "?"
        if not healthy and state == "RUNNING":
            state = "STALE"
        message = "Last report out of date" if state == "STALE" else _text(diagnostic(sup.get("message")), "")
        if "/" + str(len(AGENTS)) in message and worker_badge:
            message = ""
        if guarded(sup):
            message = "Guardian OK" if guardian_matches(sup, guardian, now) else "GUARDIAN UNVERIFIED"
        row((" Supervisor  ", SUB), (state, POS if healthy else NEG),
            f"   Pulse {beat}   Restarts {_number(sup.get('restarts'), 0)}",
            ("   " + message, SUB if healthy else WARN) if extra or not worker_badge or wide else "",
            right=worker_badge if not extra else None)
    else:
        row((" Supervisor  ", SUB), ("No heartbeat on file", WARN), right=worker_badge if not extra else None)

    if worker_badge and extra:
        counts = []
        for key in ("ballots", "restarts", "errors"):
            total = sum(_number(_mapping(workers.get(a)).get(key), 0) for a in AGENTS)
            counts.append(f"{key.title()} {total}")
        row(" ", worker_badge, ("  " + "   ".join(counts), SUB))
        extra -= 1
    if extra:
        row((" Session     ", SUB),
            "   ".join(f"{k.title()} {_number(totals.get(k), 0)}" for k in
                       ("scans", "approved", "vetoes", "entries", "errors")))
        extra -= 1
    if extra and cols >= 74 and len(curve) > 1:
        tail = curve[-min(cols - 46, 64):]
        row((" Equity trail  ", SUB), (_sparkline(tail), ACCENT),
            right=(f"Low {_usd(min(tail))}   High {_usd(max(tail))} ", SUB))
        extra -= 1
    if extra and len(scans) > 1:
        row((" Queue       ", SUB), "   ".join(
            f"{_text(s.get('symbol'))} {_number(s.get('yes'), 0)}/12"
            + (" VETO" if s.get("vetoes") else "") for s in scans))
        extra -= 1

    if extra and real and scan:
        screen = market_screen(scan)
        yes = screen["yes"] if screen["yes"] is not None else "-"
        row((" Market votes  ", SUB), (f"{yes}/9   {screen['reason']}", POS if screen["met"] else WARN),
            right=("7/9 minimum · diagnostic only ", SUB))
        extra -= 1
    context = review_context(scan)
    if extra and real and scan and (scan.get("mint_check") or scan.get("token_program")):
        row((" Mint check    ", SUB), _text(diagnostic(scan.get("token_program"))), " · ",
            _text(diagnostic(scan.get("mint_check"))))
        extra -= 1
    if extra and real and context.get("quote_check"):
        row((" Quote check   ", SUB), _text(context["quote_check"]))
        extra -= 1

    coverage = coverage_rows(scan)
    compact_coverage = ""
    if coverage:
        gaps = [label for label, present, _ in coverage if not present]
        status_line = (f"{len(coverage)-len(gaps)}/{len(coverage)} available"
                       + ("   Gaps " + ", ".join(gaps) if gaps else ""))
        if extra:
            row((" Evidence      ", SUB), (status_line, WARN if gaps else POS))
            extra -= 1
        elif gaps:
            compact_coverage = "Gaps " + ", ".join(gaps)
    if extra and (line := context_line(context)):
        row((" Context only  ", SUB), _text(line))
        extra -= 1

    votes = {_text(v.get("agent")): v for v in _objects(scan.get("votes"))}
    legacy = legacy_roles(scan)
    labels = roster_labels(scan or status)
    vetoes = [diagnostic(x) for x in _strings(scan.get("vetoes"))]
    faults = [diagnostic(x) for x in _strings(scan.get("faults"))]
    if scan:
        title = f" {slot + 1}/{len(scans)}  {_text(scan.get('symbol'))}  {_short(scan.get('mint'))}"
        if source != mode:
            title = f" {source.upper()}  " + title.strip()
        vote_count = f"{_number(scan.get('yes'), 0)}/12 YES  "
        if legacy:
            result = ("EARLIER ROLES", WARN)
        elif vetoes:
            result = ("VETO " + " + ".join(ROLE_NAMES.get(v, v) for v in vetoes), NEG)
        elif faults or market_strategy(scan) and scan.get("approved") and not market_screen(scan)["met"]:
            result = ("FAULT", NEG)
        elif scan.get("approved") is True and real and not armed:
            result = ("WATCH ONLY", WARN)
        elif scan.get("approved") is True and source != mode:
            result = ("DEMO ONLY", WARN)
        elif scan.get("approved") is True:
            result = ("APPROVED", POS)
        else:
            result = ("REJECTED", WARN)
        row(title, ("  " + _price(scan.get("price")), ACCENT),
            right=(vote_count + result[0] + " ", result[1]), base=HEAD)
        amount = _usd(scan.get("amount"))
        if real and (not profile or not float(profile.min_entry) <= _number(scan.get("amount"), 0)
                     <= float(cap if cap is not None else profile.max_entry)):
            amount = "-"
        row((" Action  ", SUB), _text(diagnostic(scan.get("action"))),
            ("   " + "; ".join(faults), NEG) if faults else "",
            right=(f"Size {amount} ", SUB) if not faults and amount != "-" and not unavailable else None)
    else:
        row(" Candidate  /  No completed votes", right=(f"Threshold {APPROVALS}/12 ", SUB), base=HEAD)
        row((" Action  ", SUB), "No entry without a complete vote and both risk checks")
    show_pid = bool(health) and not legacy and cols >= 89
    show_state = show_pid and cols >= 101
    show_ballots = show_pid and cols >= 110
    detail = ("    PID   " if show_pid else "") + ("Worker      " if show_state else "")
    detail += "Ballots  " if show_ballots else ""
    indent = 35 + len(detail)
    row(" Agent              ", detail, "Vote    Conf.  Reason",
        right=(f"{APPROVALS}/12 + both veto checks ", SUB) if cols - indent >= 35 else None, base=BAR)
    for name in (LEGACY_NAMES if legacy else AGENTS):
        pid, worker_state, active = health.get(name, ("-", "", False))
        process = f"{pid:>7}   " if show_pid else ""
        if show_state:
            process += f"{worker_state:<12}"
        if show_ballots:
            ballots = _number(_mapping(workers.get(name)).get("ballots"), 0)
            process += f"{ballots:>7}  "
        item = votes.get(name, {})
        vote = item.get("vote")
        if name in vetoes or (name in VETOES and vote == "NO"):
            label, color = "VETO", NEG
        elif vote == "YES":
            label, color = "YES", POS
        elif vote == "NO":
            label, color = "NO", WARN
        else:
            label, color = "-", SUB
        confidence = _number(item.get("confidence"))
        conf = f"{confidence:.0f}%" if confidence is not None and 0 <= confidence <= 100 else "-"
        reason = _text(diagnostic(item.get("reason"), name), "Pending" if not item else "-")
        wrapped = [reason]
        if label == "VETO" and extra and cols > 70:
            wrapped = textwrap.wrap(reason, width=cols - indent, max_lines=min(4, extra + 1),
                                    placeholder="...") or ["-"]
        nameplate = name if legacy else labels[name]
        row((f" {nameplate:<17}", ACCENT if name in VETOES else ""),
            ("! ", NEG) if health and not legacy and not active else "  ", (process, SUB if active else NEG),
            (f"{label:<7}", color), (f"{conf:>5}   ", SUB),
            (wrapped[0], color if label == "VETO" else "" if item else SUB))
        for more in wrapped[1:]:
            row(" " * indent, (more, color))
            extra -= 1

    if positions and extra >= len(positions):
        row(" Positions        Entry           Last             Quantity", right=("Open PnL ", SUB), base=BAR)
        for pos in positions:
            mark = " STALE" if pos.get("mint") in stale else ""
            qty = _number(pos.get("qty"), 0)
            row(" " + set_cell_size(_text(pos.get("symbol")), 17),
                f"{_price(pos.get('entry')):<16}{_price(pos.get('price')):<17}{qty:.7g}",
                (mark, WARN), right=_pnl(pos.get("pnl")))
        extra -= len(positions)
    else:
        row((" Positions  ", ACCENT), "    ".join(
            f"{_text(x.get('symbol'))} {_usd(x.get('pnl'), signed=True)}" for x in positions)
            or ("Unavailable" if unavailable else "No open positions"), base=BAR)
    if history and extra:
        count = min(4, len(history), extra)
        row(" Recent fills     UTC           Token            Action", right=("PnL ", SUB), base=BAR)
        for x in reversed(history[-count:]):
            row(" " * 18, f"{_utc(x.get('at')):<14}", set_cell_size(_text(x.get("symbol")), 17),
                _text(diagnostic(x.get("action"))), right=_pnl(x.get("pnl")))
        extra -= count
    elif history:
        x = history[-1]
        row((" Last fill  ", ACCENT), _utc(x.get("at")), "   ", _text(x.get("symbol")), "   ",
            _text(diagnostic(x.get("action"))), right=_pnl(x.get("pnl")))
    else:
        empty = "No live fills recorded" if real else "No paper fills recorded"
        row((" PnL history  ", SUB), "Unavailable" if unavailable else empty)

    feeds = [f"{_text(diagnostic(k))}  {_text(source_text(k, v))}"
             for k, v in _mapping(status.get("sources")).items() if display_source(status, k)]

    def trouble(s):
        return any(k in s.lower() for k in ("error", "fail", "stale", "missing", "timeout",
                                             "unavailable", "offline", "rate limit", "http 4", "http 5",
                                             "expired", "invalid", "halt", "bad candles", "not configured",
                                             "not connected", "not enabled", "disabled", "0 dev", "0 social"))

    feeds.sort(key=trouble, reverse=True)
    n = min(len(feeds), 1 + extra)
    if compact_coverage:
        row((" Evidence   ", SUB), (compact_coverage, WARN))
    elif n > 1:
        for i, info in enumerate(feeds[:n]):
            row((" Sources    " if i == 0 else " " * 12, SUB),
                (info, WARN if trouble(info) else ""))
        extra -= n - 1
    else:
        row((" Sources    ", SUB), ("    ".join(feeds) or "No feed update",
                                      WARN if any(map(trouble, feeds)) else ""))
    for i, event in enumerate(reversed(events[-min(extra + 1, 3):] or ["No recent events"])):
        row((" Events     " if i == 0 else " " * 12, SUB), (event, WARN if trouble(event) else ""))
    row(" Ctrl+C closes this view", right=("Stop engine   python main.py stop ", SUB), base=BAR)
    return Group(*rows)


def _read(path: Path) -> dict:
    try:
        return _mapping(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, RecursionError):
        return {}


def monitor(state_dir: Path, once: bool = False) -> None:
    """Follow atomic snapshots. Closing the view leaves the worker running."""
    console = Console(highlight=False, markup=False)

    def frame() -> Group:
        status = _read(state_dir / "status.json")
        status["supervisor"] = _read(state_dir / "supervisor.json")
        status["guardian"] = _read(state_dir / "guardian.json")
        return render(status, console.width, console.height)

    if once:
        console.print(frame())
        return
    try:
        with Live(console=console, screen=True, auto_refresh=False, vertical_overflow="crop") as live:
            while True:
                live.update(frame(), refresh=True)
                time.sleep(0.5)
    except KeyboardInterrupt:
        pass
