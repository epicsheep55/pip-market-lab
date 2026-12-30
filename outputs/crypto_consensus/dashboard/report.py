"""Self-contained, read-only account report. No client-side network calls."""
from __future__ import annotations

import base64
import hashlib
import math
import time
import unicodedata
from datetime import datetime, timezone
from html import escape

from core.limits import BALANCE, BUDGET
from core.models import AGENTS, ROLE_NAMES, VETOES
from dashboard.health import (
    LEGACY_NAMES, context_line, coverage_rows, diagnostic, duplicate_pids, entry_cap, entry_session,
    guarded, guardian_matches, legacy_roles, linked, market_screen, prior_budget,
    protective_policy, review_context, risk_profile, source_text, stops_active,
    trading_result, unverified_session, wallet_label, display_source, roster_labels, strategy_matches,
    market_strategy,
)


def _text(raw, default="—"):
    if not isinstance(raw, (str, int, float)):
        return default
    clean = "".join(ch for ch in str(raw)[:1100]
                    if unicodedata.category(ch) not in ("Cc", "Cf", "Cs"))
    return escape(clean.strip()) or default


def _num(raw, default=None):
    if type(raw) in (int, float) and -1e70 <= raw <= 1e70 and math.isfinite(raw):
        return raw
    return default


def _count(raw):
    return f"{int(_num(raw, 0)):,}"


def _obj(value):
    return value if isinstance(value, dict) else {}


def _items(value):
    return value if isinstance(value, (list, tuple)) else []


def _records(value):
    return [row for row in _items(value) if isinstance(row, dict)]


def _utc(value, date=False):
    try:
        return datetime.fromtimestamp(_num(value), timezone.utc).strftime(
            "%d %b %Y · %H:%M:%S UTC" if date else "%H:%M:%S")
    except (TypeError, ValueError, OSError, OverflowError):
        return "—"


def _money(value):
    n = _num(value)
    if n is None:
        return "—"
    return f"${n:,.2f}"


def _price(value):
    n = _num(value)
    if n is None or n <= 0:
        return "—"
    return f"${n:,.7g}"


def _gain(value):
    n = _num(value)
    if n is None:
        return "—"
    sign, color = ("+", "up") if n > 0 else ("−", "down") if n < 0 else ("", "")
    return f'<span class="{color}">{sign}${abs(n):,.2f}</span>'


def _mint(raw):
    if not isinstance(raw, str) or not raw.strip():
        return ""
    short = raw if len(raw) <= 15 else raw[:6] + "…" + raw[-5:]
    return f'<code title="{_text(raw)}">{_text(short)}</code>'


def _equity_curve(portfolio):
    values = [val for x in _records(portfolio.get("equity_curve"))[-120:]
              if (val := _num(x.get("equity"))) is not None]
    if len(values) < 2:
        return '<p class="hint">Waiting for the next equity mark</p>'
    lo, hi = min(values), max(values)
    points = [(3 + 294 * i / (len(values) - 1),
               21 if hi == lo else 36 - 30 * (v - lo) / (hi - lo))
              for i, v in enumerate(values)]
    path = " ".join(f"{x:.2f},{y:.2f}" for x, y in points)
    caption = f"{len(points)} marks, low {_money(lo)}, high {_money(hi)}"
    return f"""<svg class="curve" role="img" aria-label="{caption}" viewBox="0 0 300 44"
                preserveAspectRatio="none"><title>{caption}</title>
        <defs><linearGradient id="wash" x1="0" y1="0" x2="0" y2="1">
          <stop stop-color="#3874df" stop-opacity=".24"/><stop offset="1" stop-color="#3874df" stop-opacity=".01"/>
        </linearGradient></defs>
        <path d="M3 42 L{path} L297 42Z" fill="url(#wash)"/>
        <polyline points="{path}" stroke="#346bd6" stroke-width="2.2" vector-effect="non-scaling-stroke"
                  stroke-linejoin="round" fill="none"/>
        <circle cx="297" cy="{points[-1][1]:.2f}" r="3" fill="#346bd6"/>
        </svg>"""


def _verdict(scan, preview, real):
    if preview:
        return "PREVIEW", "amber"
    if scan.get("vetoes"):
        return "VETO", "red"
    if scan.get("faults") or market_strategy(scan) and scan.get("approved") and not market_screen(scan)["met"]:
        return "FAULT", "red"
    if scan.get("entered") is True:
        return ("BUY" if real else "PAPER BUY"), "green"
    if scan.get("approved") is True:
        return "NO FILL", "amber"
    return "SKIP", "gray"


def _candidate(scan, mode, real):
    yes = max(0, min(12, int(_num(scan.get("yes"), 0))))
    preview = scan.get("source") == "mock" and mode == "live"
    result, color = _verdict(scan, preview, real)
    markers = "".join(f'<i class="{"on" if i < yes else "off"}"></i>' for i in range(12))
    return f"""<th scope="col">
        <span class="label candidate"><b>{_text(scan.get("symbol"))}</b>
        <small class="flag {color}">{result}</small></span>{_mint(scan.get("mint"))}
        <span class="quote">{_price(scan.get("price"))}</span>
        <span class="label meter"><span class="bars">{markers}</span><b>{yes}/12</b></span></th>"""


def _cell(row, agent, scan, name):
    vote = row.get("vote")
    conf = _num(row.get("confidence"))
    label = "NO · VETO" if vote == "NO" and agent in VETOES else vote
    if vote not in ("YES", "NO"):
        return '<td><span class="flag amber">MISSING</span></td>'
    color = "green" if vote == "YES" else "red" if agent in VETOES else "gray"
    pct = f"{conf:g}%" if conf is not None and 0 <= conf <= 100 else "—"
    return f"""<td><details class="ballot">
        <summary aria-label="{_text(scan.get("symbol"))}, {name}, {label}, confidence {pct}. Show reason">
        <span class="flag {color}">{label}</span><span class="confidence">{pct}</span></summary>
        <div class="reason">{_text(diagnostic(row.get("reason"), agent), "No reason supplied")}</div>
        </details></td>"""


def _matrix(scans, mode, agents, real):
    if not scans:
        return '<p class="empty">Waiting for the first set of votes.</p>'
    # Avoid attributing an earlier combined social vote to either of the new roles.
    current = [scan for scan in scans if not legacy_roles(scan) and not market_strategy(scan)]
    strength = [scan for scan in scans if not legacy_roles(scan) and market_strategy(scan)]
    earlier = [scan for scan in scans if legacy_roles(scan)]
    return ((_vote_table(current, mode, agents, real, ROLE_NAMES, "matrix") if current else "")
            + ('<h2>Strength and pool stability</h2>'
               + _vote_table(strength, mode, agents, real, roster_labels(strength[0]),
                             "strength-matrix" if current else "matrix") if strength else "")
            + ('<h2>Earlier roles</h2><p class="hint">Historical votes only. '
               'Excluded from the current market screen.</p>'
               + _vote_table(earlier, mode, {}, real,
                             {a: a.replace("_", " ").title() for a in LEGACY_NAMES},
                             "earlier-matrix") if earlier else ""))


def _vote_table(scans, mode, agents, real, labels, table_id):
    indexed = [{v["agent"]: v for v in _records(s.get("votes")) if isinstance(v.get("agent"), str)}
               for s in scans]
    headers = "".join(_candidate(s, mode, real) for s in scans)
    rows = []
    for agent, name in labels.items():
        cells = "".join(_cell(votes.get(agent, {}), agent, s, name) for votes, s in zip(indexed, scans))
        guard = '<small class="guard">Veto</small>' if agent in VETOES else ""
        faults = _num(_obj(agents.get(agent)).get("faults"), 0)
        warn = f'<small class="down">{_count(faults)} faults</small>' if faults else ""
        rows.append(f'<tr><th scope="row" data-agent="{agent}">{name}'
                    f'{guard}{warn}</th>{cells}</tr>')
    actions, screens = [], []
    for scan in scans:
        faults = " ".join(_text(diagnostic(x)) for x in _items(scan.get("faults")))
        actions.append(f'<td>{_text(diagnostic(scan.get("action")))} <span class="down">{faults}</span></td>')
        if real:
            screen = market_screen(scan)
            count = screen["yes"] if screen["yes"] is not None else "—"
            context = review_context(scan)
            detail = " · ".join(_text(diagnostic(value)) for value in (
                scan.get("token_program"), scan.get("mint_check"), context.get("quote_check")) if value)
            if line := context_line(context):
                detail += f'<span class="sub">Context only · {_text(line)}</span>'
            for label, available, status in coverage_rows(scan):
                state = "Available" if available else "Incomplete"
                text = state + (" · " + _text(status) if status else "")
                detail += (f'<span class="sub{"" if available else " caution"}">'
                           f'<b>{label}</b> · {text}</span>')
            screens.append(f'<td>{count}/9 · {_text(screen["reason"])}<span class="sub">{detail}</span></td>')
    row = ('<tr><th scope="row">Market votes<span class="sub">7/9 minimum<br>Diagnostic only</span></th>'
           + "".join(screens) + '</tr>') if screens else ""
    width = 184 + len(scans) * 156
    return f"""<div class="scroll" id="{table_id}">
        <table class="votes" style="min-width:{width}px" aria-label="Votes by agent and token">
        <thead><tr><th scope="col">Agent<span class="sub">Vote · confidence</span></th>{headers}</tr></thead>
        <tbody>{"".join(rows)}</tbody>
        <tfoot>{row}<tr><th scope="row">Decision</th>{"".join(actions)}</tr></tfoot></table></div>"""


def _ledger(p, real):
    positions = _records(p.get("positions"))
    history = _records(p.get("history"))
    hold = '<p class="empty">No positions open.</p>'
    fills = ('<p class="empty">No swaps recorded.</p>' if real else
             '<p class="empty">No paper fills yet.</p>')
    if positions:
        rows = "".join(
            f"""<tr><th scope="row">{_text(row.get("symbol"))} {_mint(row.get("mint"))}</th>
            <td>{_price(row.get("entry"))}</td><td>{_price(row.get("price"))}
            {" · STALE" if row.get("stale") else ""}</td><td>{_money(row.get("value"))}</td>
            <td>{_gain(row.get("pnl"))}</td></tr>""" for row in positions)
        hold = f"""<div class="scroll"><table class="ledger"><thead><tr><th>Token</th><th>Entry</th>
            <th>Last mark</th><th>Value</th><th>Open PnL</th></tr></thead><tbody>{rows}</tbody></table></div>"""
    if history:
        rows = "".join(
            f"""<tr><th scope="row">{_text(row.get("symbol"))}</th><td>{_utc(row.get("at"))}</td>
            <td>{_text(diagnostic(row.get("action"))).replace("_", " ")}</td><td>{_money(row.get("amount"))}</td>
            <td>{_gain(row.get("pnl"))}</td></tr>""" for row in reversed(history[-12:]))
        fills = f"""<div class="scroll"><table class="ledger"><thead><tr><th>Token</th><th>Time UTC</th>
            <th>Fill</th><th>Amount</th><th>Realized PnL</th></tr></thead><tbody>{rows}</tbody></table></div>"""
    return f"""<section class="card"><h2>Open positions <small>{len(positions)} / 3</small></h2>{hold}
        <h2 class="cut">{"Swap history" if real else "Paper fills"} <small>Latest 12</small></h2>{fills}</section>"""


def _account(p, real, armed, unverified):
    """Real spending limits and actual holdings must remain distinct."""
    equity = _num(p.get("equity"))
    if not real:
        net = equity - float(BUDGET) if equity is not None else None
        return "", f"""<div class="over">Total equity</div><div class="balance">
            <div><div class="value">{_money(equity)}</div><p>{_gain(net)} since start</p></div>
            {_equity_curve(p)}</div>"""
    wallet = _text(wallet_label(p.get("wallet")), "")
    address_text = f"Wallet {wallet}" if wallet else "Wallet not connected"
    detail = ("Prior budget snapshot. Verify the signer locally." if prior_budget(p) else
                 "Last known wallet data. Verify the signer locally." if unverified else _text(diagnostic(p.get("message")), ""))
    limit = _money(float(BUDGET))
    line = f"""<div class="account-note {"amber" if not armed else "blue"}">
        <strong>{address_text}</strong><span>{detail}</span><strong>Spending limit {limit}</strong></div>"""
    if equity is None:
        return line, """<div class="over">Account equity</div><div class="balance">
            <div><div class="value">—</div><p>Balance unavailable</p></div></div>"""
    net = trading_result(p)
    debit = _num(p.get("external_debits_usd"))
    if debit is not None and debit > 0:
        last = _obj(p.get("last_external_debit"))
        text = (f' Latest debit {_money(last.get("usd"))} at {_utc(last.get("at"), True)}.'
                if last else "")
        line += (f'<div class="account-note gray"><strong>External debits {_money(debit)}</strong>'
                 f'<span>These reduce risk equity and are excluded from trading PnL.{text}</span></div>')
    return line, f"""<div class="over">{"Last known equity" if unverified else "Account equity"}</div><div class="balance">
        <div><div class="value">{_money(equity)}</div><p>Net PnL {_gain(net)} · trading</p></div>
        {_equity_curve(p)}</div>"""


def _processes(workers, now, verified=True, labels=ROLE_NAMES):
    """Worker status is sampled separately from the latest round of votes."""
    rows, count = [], 0
    repeated = duplicate_pids(workers)
    for agent in AGENTS:
        rec = _obj(workers.get(agent))
        pid = rec.get("pid")
        if type(pid) is not int or pid <= 0:
            pid = None
        stamp = _num(rec.get("heartbeat"), 0)
        fresh = stamp > 0 and -5 <= now - stamp <= 8
        state = rec.get("state")
        tone = "red"
        if state in ("ready", "voting"):
            if pid is None:
                state = "no PID"
            elif pid in repeated:
                state = "duplicate PID"
            elif not verified:
                state = "unverified"
            elif not fresh:
                state = "stale"
            else:
                count += 1
                tone = "green" if state == "ready" else "blue"
        elif state in ("starting", "restarting"):
            tone = "amber"
        elif state not in ("offline", "stopped"):
            state = "unknown"
        symbol = _text(rec.get("last_symbol"))
        vote = rec.get("last_vote")
        last_at = _num(rec.get("last_at"), 0)
        same_pid = "last_pid" not in rec or pid is not None and rec["last_pid"] == pid
        last = f"{symbol} · {vote}" if same_pid and vote in ("YES", "NO") else "—"
        if last_at > 0:
            last += f' <small>{_utc(last_at)}</small>'
        errors = _num(rec.get("errors"), 0)
        rows.append(f"""<tr data-worker="{agent}"><th scope="row">{labels[agent]}</th>
            <td><span class="flag {tone}">{state.upper()}</span></td>
            <td><code>{pid if pid is not None else "—"}</code></td>
            <td>{_utc(stamp) if stamp > 0 else "—"}</td>
            <td>{_count(rec["restarts"]) if "restarts" in rec else "—"}</td>
            <td>{_count(rec["ballots"]) if "ballots" in rec else "—"}</td>
            <td class="{"down" if errors else ""}">{_count(errors) if "errors" in rec else "—"}</td>
            <td>{last}</td></tr>""")
    size = len(AGENTS)
    tone = "green" if count == size else "amber" if count else "red"
    metric = f"{count}/{size} responsive"
    link = (f'<a class="process-link" href="#voters">Voter processes'
            f'<span class="flag {tone}">{metric} ↓</span></a>')
    table = f"""<section class="card processes" id="voters">
        <div class="sectiontop"><div><h2>Voter processes <small>{_utc(now, True)}</small></h2>
        <p class="hint">Each counted process needs a unique PID, a ready or voting state and a heartbeat within 8 seconds of this snapshot.</p></div>
        <span class="flag {tone}">{metric}</span></div>
        <div class="scroll" id="voter-scroll"><table class="ledger" aria-label="Voting process health">
        <thead><tr><th>Agent</th><th>State</th><th>PID</th><th>Heartbeat UTC</th>
        <th>Restarts</th><th>Ballots</th><th>Errors</th><th>Last vote · UTC</th></tr></thead>
        <tbody>{"".join(rows)}</tbody></table></div></section>"""
    return link, table


def _sources(data):
    rows = []
    for key, value in data.items():
        text = _text(source_text(key, value))
        trouble = any(term in text.lower() for term in (
            "unavailable", "missing", "stale", "cooldown", "http 4", "http 5",
            "failed", "unknown", "expired", "timeout", "no live", "0 dev", "0 social",
            "not configured", "not connected", "not set", "not enabled", "disabled"))
        rows.append(f'<dt>{_text(diagnostic(key))}</dt><dd class="{"caution" if trouble else ""}">{text}</dd>')
    return '<dl class="feeds">' + "".join(rows) + '</dl>' if rows else '<p class="empty">Waiting for feeds.</p>'


def _warnings(status, p, scans, verified, profile):
    banners = []
    if status.get("paper") is not False and status.get("mode") == "live" and any(
            s.get("source") == "mock" for s in scans):
        banners.append(("amber", "Mock preview only. These fictional quotes cannot enter the live-feed paper account."))
    halt = _num(p.get("halt_until"), 0)
    active_account = status.get("paper") is not False or p.get("armed") is True or p.get("funded") is True
    if (status.get("paper") is False and p.get("positions") and not p.get("authorized")
            and not p.get("armed")):
        banners.append(("red", "Open positions have no automatic exits while the wallet session is closed."))
    if any(_obj(status.get("sources")).get(symbol) == "Binance USDC" for symbol in ("SOL", "BTC")):
        banners.append(("amber", "Binance prices are for monitoring. New entries need confirmed USD quotes."))
    if not profile:
        banners.append(("red", "Risk limits could not be verified. Check the local signer before relying on this report."))
    elif profile.mode == BALANCE:
        banners.append(("red", "Net balance · NO PAUSE. Entire wallet at risk. There is no account-wide drawdown pause. "
                        "Each entry still requires ten votes and both veto approvals. The 15% hard stop can fail to fill."))
    elif halt or (active_account and _num(p.get("equity"), float(BUDGET)) < float(profile.floor)):
        note = f"Next recheck at {_utc(halt, True)}." if halt > time.time() else "Waiting for a balance check."
        if status.get("paper") is False and protective_policy(p):
            policy = ("Only hard and trailing stops are enabled." if verified and stops_active(p, time.time())
                      else "Protective stops are unverified. Check the wallet session.")
            banners.append(("red", f"Entries and take profits halted. {policy} {note}"))
        else:
            banners.append(("red", f"Trading halted. The equity circuit breaker freezes entries and exits. {note}"))
    if p.get("stale"):
        banners.append(("red", "Stale position prices. Equity uses last known marks. New entries are blocked."))
    if status.get("fault_streak") or any(s.get("faults") for s in scans):
        banners.append(("red", "Agent fault detected. Affected candidates cannot be traded."))
    return "".join(f'<div class="alert {c}">{msg}</div>' for c, msg in banners)


_CSS = """
:root{color-scheme:light;--ink:#192c40;--muted:#586b7f;--line:#e2e8ee;--blue:#275dc2;
  --green:#0a7059;--red:#b13742;--amber:#8a500a}
*{box-sizing:border-box}
body{margin:0;background:#f3f6fa;color:var(--ink);font:14px/1.45 "Segoe UI",system-ui,sans-serif;
  font-variant-numeric:tabular-nums}
header{background:white;border-bottom:1px solid var(--line)}
.nav,main,footer{max-width:1390px;margin:auto;padding:0 clamp(14px,3.5vw,52px)}
.nav,.brand,.tools,.label,.intro,.sectiontop,.refresh,.balance,.health,footer{
  display:flex;align-items:center;justify-content:space-between;gap:12px}
.nav{min-height:62px;padding-block:11px}
.brand{font-size:17px;font-weight:650;letter-spacing:-.04em;gap:10px}
.tools{gap:8px}.tools .flag{padding:5px 10px}
.account-note{display:flex;align-items:center;flex-wrap:wrap;gap:6px 18px;margin-bottom:14px;
  padding:12px 17px;font-size:13px;border-radius:8px;overflow-wrap:anywhere}
.account-note span{flex:1 1 260px}.account-note code{color:inherit}
.card{background:white;border:1px solid #dce4ee;border-radius:14px;overflow:hidden;min-width:0;
  box-shadow:0 2px 3px #14365604}
h1,h2,p,dl,dd{margin:0}
h1{font-size:clamp(26px,2.5vw,34px);letter-spacing:-.04em;font-weight:660}
h2{font-size:17px;letter-spacing:-.025em;font-weight:650;padding:17px 20px}
h2 small{margin-left:6px;font-size:12px;font-weight:500;color:var(--muted);letter-spacing:0}
.intro{padding:22px 0 17px}
.hint,.sub,footer,.refresh{display:block;color:var(--muted);font-size:12px;font-weight:400}
.refresh{text-align:right}.refresh p{margin-top:4px}
button{font:inherit;font-size:12px;font-weight:600;padding:6px 10px;cursor:pointer;
  border:1px solid #d4e0ed;border-radius:7px;color:var(--blue);background:#fff}
button:hover,summary:hover{background:#edf4ff}
button:focus-visible,summary:focus-visible{outline:2px solid #245bca;outline-offset:2px}
.flag,.guard{display:inline-flex;align-items:center;justify-content:center;
  font-weight:680;letter-spacing:.035em;font-size:10.5px;line-height:1.4;white-space:nowrap;
  border-radius:5px;padding:3px 8px}
.green{background:#dcf6ed;color:var(--green)}
.red{background:#fde7ea;color:var(--red)}
.blue{background:#e8f0ff;color:#244fa7}
.gray{background:#eff2f5;color:#526373}
.amber{background:#fff0d8;color:var(--amber)}
.up{color:var(--green)}.down{color:var(--red)}.caution{color:var(--amber)}
.alert{border-left:4px solid currentColor;padding:11px 14px;margin-bottom:14px;border-radius:6px;
  font-size:13px;font-weight:600}
.summary{display:grid;grid-template-columns:1.35fr 1fr 1fr;align-items:stretch;margin-bottom:16px}
.summary>div{padding:19px 22px}
.summary>div+div{border-left:1px solid var(--line)}
.balance{align-items:flex-end;gap:20px}
.balance p{margin-top:5px;font-size:12px;color:var(--muted)}
.value{font-size:clamp(27px,3vw,37px);font-weight:660;letter-spacing:-.045em;line-height:1.2}
.over{font-size:11px;text-transform:uppercase;letter-spacing:.07em;font-weight:650;color:var(--muted)}
.curve{width:39%;height:44px;margin-bottom:6px}
.stats{display:grid;grid-template-columns:1fr auto;gap:9px 10px;font-size:13px}
dt{color:var(--muted)}dd{text-align:right;font-weight:600;overflow-wrap:anywhere}
.columns{display:grid;grid-template-columns:minmax(0,2.42fr) minmax(275px,1fr);gap:16px}
.stack{min-width:0;display:flex;flex-direction:column;gap:16px}
.sectiontop{padding:17px 20px}.sectiontop h2{padding:0}.sectiontop p{margin-top:3px}
.scroll{overflow:auto;scrollbar-width:thin}
table{width:100%;border-collapse:separate;border-spacing:0;text-align:left;font-size:13px}
td,th{padding:8px 12px;border-top:1px solid var(--line);vertical-align:middle;text-align:left;
  overflow-wrap:anywhere;font-weight:400}
th{font-weight:600}
thead th,tfoot th,tfoot td{background:#f8fafc}
thead th{padding-block:13px;vertical-align:top}
th:first-child{padding-left:20px}
.votes{table-layout:fixed}
.votes th:first-child{position:sticky;left:0;width:184px;border-right:1px solid var(--line);z-index:1}
.votes tbody th{background:white}
.votes thead th:first-child{vertical-align:bottom}
.votes th small{display:inline-flex}
.votes tbody tr:hover td,.votes tbody tr:hover th{background:#f9fbfe}
.votes tbody td{padding:5px 8px;vertical-align:top}
.votes tbody th{vertical-align:top;padding-top:10px}
.votes tfoot td{color:var(--muted);font-size:12px;padding-block:13px}
.votes .sub{margin-top:5px}
.guard{margin-left:6px;font-size:10px;border:1px solid #efcdd0;color:var(--red);padding:1px 5px}
th .down{margin-left:5px}
.candidate{gap:4px;margin-bottom:3px;flex-wrap:wrap}
.candidate b{font-size:14px;overflow-wrap:anywhere}
code{font:11px/1.4 Consolas,monospace;color:var(--muted)}
.quote{display:block;margin:7px 0;color:#354c64;font-weight:500;font-size:12px}
.meter{gap:8px}
.meter b{font-size:12px}
.bars{display:grid;grid-template-columns:repeat(12,1fr);gap:2px;flex:1}
.bars i{height:8px;border-radius:2px;background:#dce4ed}
.bars .on{background:#3775d6}
.bars i:nth-child(10){margin-left:2px}
summary{cursor:pointer;list-style:none;display:flex;align-items:center;gap:8px;padding:3px 5px;
  border-radius:6px}
summary::-webkit-details-marker{display:none}
summary::after{content:"";display:inline-block;width:5px;height:5px;
  border-right:1px solid #798da1;border-bottom:1px solid #798da1;transform:rotate(45deg);
  margin:0 4px 3px auto}
details[open] summary::after{transform:rotate(225deg);margin-bottom:0}
.ballot .flag{min-width:41px}
.confidence{color:var(--muted);font-size:12px}
.reason{padding:5px;font-size:12px;line-height:1.5;overflow-wrap:anywhere;color:#354c64}
.pad{padding:0 20px 18px}
.health{margin-bottom:12px}
.health strong{font-size:14px;overflow-wrap:anywhere}
.process-link{display:flex;align-items:center;justify-content:space-between;color:var(--blue);
  border-top:1px solid var(--line);margin-top:14px;padding-top:12px;font-size:13px;text-decoration:none}
.process-link:hover{text-decoration:underline}
.processes{margin-top:16px;scroll-margin-top:12px}
.processes .sectiontop{flex-wrap:wrap}
.processes td small{margin-left:6px;color:var(--muted);font-size:11px}
.processes .ledger tbody th{position:sticky;left:0;background:#fff;border-right:1px solid var(--line)}
.processes tr:hover td,.processes .ledger tbody tr:hover th{background:#f9fbfe}
.counts{display:grid;grid-template-columns:repeat(3,1fr);padding:0 20px 16px;gap:9px}
.counts div{font-size:12px;color:var(--muted)}
.counts strong{display:block;font-size:23px;line-height:1.3;color:var(--ink);font-weight:620}
.cut{border-top:1px solid var(--line)}
.feeds{display:grid;grid-template-columns:auto 1fr;font-size:12px;padding:0 20px 12px}
.feeds dt,.feeds dd{padding:8px 0;border-top:1px solid var(--line)}
.feeds dd{padding-left:10px;font-weight:500}
.events{padding:0 20px 16px 36px;font-size:12px;color:var(--muted);overflow-wrap:anywhere}
.events li+li{margin-top:6px}
.ledger th,.ledger td{white-space:nowrap}
.ledger th:not(:first-child),.ledger td{text-align:right}
.ledger tr>:last-child{padding-right:20px}
.empty{padding:16px 20px 21px;background:#fafbfd;font-size:13px;color:var(--muted)}
footer{margin-block:18px 24px}
@media(max-width:1080px){
  .columns{grid-template-columns:100%}
  aside.stack{display:grid;grid-template-columns:1fr 1fr;align-items:start}
  .summary>div{padding:16px}
  .summary{grid-template-columns:1fr 1fr 1fr}
}
@media(max-width:720px){
  .intro{align-items:flex-start;gap:8px;flex-direction:column}
  .refresh{display:flex;align-items:center;gap:10px;flex-wrap:wrap;text-align:left}
  .summary{grid-template-columns:1fr 1fr}
  .summary>div:first-child{grid-column:1/-1;border-bottom:1px solid var(--line)}
  .summary>div:nth-child(2){border-left:0}
  .summary>div{padding:12px}
  .stats{font-size:12px;gap:8px}
  .nav{flex-wrap:wrap;gap:8px}.brand{font-size:15px}
  .sectiontop{padding:14px;align-items:flex-start}
  .sectiontop button{flex-shrink:0}
  aside.stack{grid-template-columns:1fr}
  .votes th:first-child{width:128px;padding-left:11px;font-size:12px}
  .votes .guard{display:block;width:fit-content;margin:3px 0 0}
}
@media(max-width:460px){
  .summary{grid-template-columns:1fr}.summary>div+div{border-left:0}
  .summary>div:last-child{border-top:1px solid var(--line)}
}
@media print{.refresh,button{display:none}.columns{display:block}.card{margin-bottom:15px}.scroll{overflow:visible}}
"""

_JS = """
const el = id => document.getElementById(id);
const cells = [...document.querySelectorAll('.ballot')];
let paused = false;
let next = Date.now() + 20000;
const age = () => {
  const beat = el('beat');
  const state = el('state');
  const now = Date.now() / 1000;
  const elapsed = now - Number(beat.dataset.at);
  if (Number(beat.dataset.at) > 0) {
    beat.textContent = elapsed < -5 ? 'Clock mismatch' : Math.max(0, Math.floor(elapsed)) + 's ago';
  }
  const stale = elapsed > 30 || elapsed < -5;
  if (state.dataset.watch === 'yes' && stale) {
    state.textContent = 'STALE';
    state.className = 'flag red';
    el('stale').hidden = false;
    el('message').textContent = 'Heartbeat out of date';
  }
  const last = Number(el('worker').dataset.at);
  if (last > 0 && (now - last > Number(el('worker').dataset.max) || last - now > 5)) {
    el('worker').hidden = false;
  }
};
const tick = () => {
  age();
  const inspecting = cells.some(node => node.open);
  const suspended = paused || inspecting || !!window.getSelection()?.toString();
  const remaining = Math.ceil((next - Date.now()) / 1000);
  el('countdown').textContent = suspended ? 'Updates paused' : 'Refresh in ' + Math.max(0,remaining) + 's';
  if (suspended) next = Date.now() + 20000;
  if (!suspended && remaining <= 0) {
    try {
      history.replaceState({y:scrollY, x:el('matrix')?.scrollLeft || 0, wx:el('voter-scroll')?.scrollLeft || 0}, '');
    } catch {}
    location.reload();
  }
};
if (history.state && Number.isFinite(history.state.y)) {
  requestAnimationFrame(() => {
    scrollTo(0, history.state.y);
    if (el('matrix')) el('matrix').scrollLeft = history.state.x || 0;
    if (el('voter-scroll')) el('voter-scroll').scrollLeft = history.state.wx || 0;
  });
}
el('pause').onclick = () => {
  paused = !paused;
  el('pause').textContent = paused ? 'Resume' : 'Pause';
  tick();
};
el('refresh').onclick = () => location.reload();
el('expand').onclick = () => {
  const open = !cells.some(node => node.open);
  cells.forEach(node => node.open = open);
  tick();
};
cells.forEach(node => node.ontoggle = () => {
  el('expand').textContent = cells.some(item => item.open) ? 'Close reasons' : 'All reasons';
  tick();
});
tick();
setInterval(tick, 1000);
"""


def report_html(status: dict, supervisor: dict, guardian: dict | None = None) -> str:
    """Render one snapshot for local use. No status values enter the script."""
    status, supervisor = _obj(status), _obj(supervisor)
    p = _obj(status.get("portfolio"))
    real = status.get("paper") is False
    guardian = _obj(guardian)
    now = time.time()
    old = real and prior_budget(p)
    profile = risk_profile(p if real else {})
    verified = profile is not None and linked(status, supervisor, guardian, now)
    verify_session = real and (unverified_session(p, verified, now) or not strategy_matches(status))
    armed = real and verified and strategy_matches(status) and entry_session(p, now)
    scans = _records(status.get("scans"))
    if real:
        scans = [] if not profile else [s for s in scans if s.get("source") in ("live", "real")]
    scans = scans[:6]
    mode = status.get("mode")
    agents, totals = _obj(status.get("agents")), _obj(status.get("totals"))
    events = _items(status.get("events"))[-5:]
    sources = {k: v for k, v in _obj(status.get("sources")).items() if display_source(status, k)}
    rule = ("10 of 12 must agree. Holder stability, Migration, Liq Hunter, Size Calc, Sniper, "
            "Exit Manager, Rug Filter and Risk Gate must all vote YES." if market_strategy(status)
            else "10 of 12 must agree. Rug Filter and Risk Gate must both vote YES.")
    evidence = ("Price, pool and holder checks use separate readings from the last hour. "
                "An issuer warning blocks entry." if market_strategy(status)
                else "If X and Telegram both lack evidence, all ten other roles must vote YES.")
    pulse = _num(supervisor.get("at"), 0)
    watching = supervisor.get("state") in ("running", "starting", "restarting")
    stale = watching and not -5 <= now - pulse <= 30
    phase = _text(status.get("phase"), "waiting")
    stamp = _num(status.get("at"), 0) if (real or mode == "live") and watching else 0
    max_age = max(90, _num(status.get("interval"), 60) + 80)
    worker_stale = bool(stamp and not -5 <= now - stamp <= max_age)
    state = "STALE" if stale else _text(supervisor.get("state"), "offline").upper()
    tone = "green" if state == "RUNNING" else "amber" if state in ("STARTING", "RESTARTING") else "red"
    message = "Heartbeat out of date" if stale else _text(diagnostic(supervisor.get("message")), "No heartbeat recorded")
    process_link, process_table, guard_rows = "", "", ""
    if guarded(supervisor):
        match = guardian_matches(supervisor, guardian, now)
        guard_rows = (f'<dt>Guardian</dt><dd class="{"up" if match else "down"}">'
                      f'{"Monitoring" if match else "Unverified"}</dd>'
                      f'<dt>Guardian pulse UTC</dt><dd>{_utc(guardian.get("at"))}</dd>'
                      f'<dt>Supervisor restarts</dt><dd>{_count(guardian.get("restarts"))}</dd>')
        if not match:
            message = "Guardian heartbeat or supervisor link unverified"
            tone = "amber"
    if "workers" in status:
        process_link, process_table = _processes(_obj(status["workers"]), now, verified, roster_labels(status))
        # Preserve operational notices, never repeat a cached count as current.
        if not stale and "/" + str(len(AGENTS)) in message:
            message = "Voter status sampled at " + _utc(now) + " UTC"
    if real:
        source, source_color = ("AUTOMATIC SWAPS · MAINNET", "red") if armed else (
            "REAL MARKET / WATCH ONLY", "amber")
        if not armed and p.get("authorized"):
            source, source_color = "AUTO AUTHORIZED · WAITING", "red"
        if verified and stops_active(p, now):
            source, source_color = "PROTECTIVE STOPS ONLY", "red"
        if verify_session:
            source, source_color = "SESSION UNVERIFIED", "red"
        if not profile:
            source, source_color = "RISK PROFILE UNVERIFIED", "red"
        if old:
            source, source_color = "PRIOR BUDGET · VERIFY SIGNER", "red"
    elif mode == "mock":
        source, source_color = "OFFLINE DEMO", "amber"
    elif mode == "live" and any(s.get("source") == "mock" for s in scans):
        source, source_color = "MOCK PREVIEW", "amber"
    elif mode == "live":
        source, source_color = "MARKET FEED", "blue"
    else:
        source, source_color = "WAITING FOR DATA", "gray"
    account_note, balance = _account(p, real, armed, verify_session or not profile)
    desk = "Solana trading desk" if real else "Solana paper desk"
    paper_tag = "" if real else '<span class="flag blue">PAPER ONLY</span>'
    footer = ("Read-only mainnet report" if armed else "Watch only · Automatic execution disabled") if real else (
        "Simulated USD · No wallet connection")
    if real and p.get("authorized") and not armed:
        footer = "Wallet authorized · Swaps can resume once checks clear"
        if verified and stops_active(p, now):
            footer = "Protective stops only · Entries and take profits paused"
    if verify_session or not profile:
        footer = "Wallet session unverified · Check the local signer"
    if old:
        footer = "Prior budget snapshot · Current wallet session unverified"
    if not profile:
        risk_rows = "<dt>Risk profile</dt><dd>Unverified</dd>"
        halt_rule = "Check the local signer for the account policy"
    elif real and not p.get("funded") and not p.get("authorized") and not p.get("armed") and not p.get("halt_until"):
        risk_rows = "<dt>Wallet choices</dt><dd>Net balance or fixed · Set locally</dd><dt>Entry with costs</dt><dd>10% max</dd>"
        halt_rule = ("The first confirmation selects the wallet profile. Net balance has no account-wide "
                     "pause and can lose the entire balance. Fixed limits pause below $8.50")
    else:
        risk_rows = (f"<dt>Entry with costs</dt><dd>${profile.min_entry}–${profile.max_entry} · 10% max</dd>")
        if profile.mode == BALANCE:
            risk_rows += "<dt>Account pause</dt><dd>Off · net balance</dd>"
            halt_rule = "The entry range uses the first net balance. The cap is 10% of current equity including costs"
        else:
            risk_rows += f"<dt>24h halt below</dt><dd>${profile.floor}</dd>"
            halt_rule = ("Halt allows only hard and trailing stops with an active session"
                         if real and protective_policy(p) else "All buys and sells pause during a halt")
        cap = entry_cap(p, profile) if real else None
        if cap is not None:
            amount = f"${cap}" if cap >= profile.min_entry else "Below minimum"
            risk_rows += f"<dt>Cap at last mark</dt><dd>{amount}</dd>"
    fill_note = "Swap execution depends on available liquidity." if real else "Fills use observed prices."
    age = f"{max(0, int(now - pulse))}s ago" if pulse else "—"
    event_list = ("<h2 class='cut'>Recent events</h2><ul class='events'>" +
                  "".join(f"<li>{_text(diagnostic(e))}</li>" for e in reversed(events)) + "</ul>") if events else ""
    stale_tag = "" if stale else "hidden"
    worker_tag = "" if worker_stale else "hidden"
    script_hash = base64.b64encode(hashlib.sha256(_JS.encode()).digest()).decode()
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-{script_hash}'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{desk} · Consensus monitor</title><style>{_CSS}</style></head><body>
<header><div class="nav"><div class="brand">
<svg aria-hidden="true" viewBox="0 0 34 34" width="32" height="32">
<rect width="34" height="34" rx="9" fill="#2458bd"/>
<path fill="none" stroke="white" stroke-width="3" stroke-linecap="round" d="M8 23V15M14 23V8M20 23V17M26 23V12"/>
</svg>{desk}</div>
<div class="tools">{paper_tag}<span class="flag {source_color}">{source}</span></div></div></header>
<main>
<div class="intro"><div><h1>Consensus monitor</h1><p class="hint">
Scan #{_count(status.get("cycle"))} · {phase.capitalize()} · {_utc(status.get("at"), True)}</p></div>
<div class="refresh"><button id="pause">Pause</button> <button id="refresh">Refresh now</button>
<p id="countdown">Refresh in 20s</p></div></div>
<noscript><p class="alert amber">Static report. Reload the page to see the latest snapshot.</p></noscript>
<div class="alert red" role="alert" id="stale" {stale_tag}>Supervisor heartbeat is stale. Refresh to verify the worker before relying on this snapshot.</div>
<div class="alert amber" id="worker" data-at="{stamp}" data-max="{max_age}" {worker_tag}>The last candidate scan is overdue. Quotes and votes may be outdated.</div>
{_warnings(status,p,scans,verified,profile)}
{account_note}
<section class="card summary" aria-label="{"Account" if real else "Paper"} balances">
<div>{balance}</div>
<div><dl class="stats"><dt>Available cash</dt><dd>{_money(p.get("cash_usd", p.get("cash")))}</dd>
<dt>Realized PnL</dt><dd>{_gain(p.get("realized"))}</dd>
<dt>Unrealized PnL</dt><dd>{_gain(p.get("unrealized"))}</dd></dl></div>
<div><dl class="stats"><dt>Open positions</dt><dd>{len(_records(p.get("positions")))} / 3</dd>
{risk_rows}</dl></div>
</section>
<div class="columns"><div class="stack">
<section class="card"><div class="sectiontop"><div><h2>Latest votes</h2>
    <p class="hint">{rule}</p></div>
<button id="expand" {"disabled" if not scans else ""}>All reasons</button></div>
{_matrix(scans, mode, agents, real)}</section>
{_ledger(p, real)}
</div>
<aside class="stack">
<section class="card"><h2>Supervisor <small>Non-voting</small></h2>
<div class="pad"><div class="health">
<strong id="message">{message}</strong>
<span class="flag {tone}" id="state" data-watch="{"yes" if watching else "no"}">{state}</span></div>
<dl class="stats"><dt>Heartbeat</dt><dd id="beat" data-at="{pulse}">{age}</dd>
{guard_rows}
<dt>Scanner restarts</dt><dd>{_count(supervisor.get("restarts"))}</dd>
<dt>Recorded errors</dt><dd>{_count(totals.get("errors"))}</dd></dl>
{process_link}
</div><h2 class="cut">Candidate history</h2><div class="counts">
<div><strong>{_count(totals.get("scans"))}</strong>Evaluated</div>
<div><strong>{_count(totals.get("vetoes"))}</strong>Vetoed</div>
<div><strong>{_count(totals.get("entries"))}</strong>Buys</div></div>
{event_list}</section>
<section class="card"><h2>Data coverage</h2>{_sources(sources)}
{"<p class='hint pad'>GMGN is optional. Native Solana USDC and the 0.01 SOL fee reserve share the total budget. USDT cannot count as USDC. Fees and token account rent can block a small order.</p>" if real else ""}
<p class="hint pad">Missing evidence gives that role a NO. {evidence} Either veto blocks entry.</p></section>
<section class="card"><h2>Exit rules</h2><div class="pad">
<dl class="stats"><dt>Hard stop</dt><dd>−15%</dd><dt>Take profit</dt><dd>+20% / +40%</dd>
<dt>Trail after first sale</dt><dd>10%</dd></dl></div>
<p class="hint pad">{halt_rule}. {fill_note} Price gaps and offline signers can push losses beyond the stop.</p>
</section>
</aside></div>
{process_table}
</main><footer>{footer} · Confidence describes evidence quality, not profit probability.</footer>
<script>{_JS}</script></body></html>"""
