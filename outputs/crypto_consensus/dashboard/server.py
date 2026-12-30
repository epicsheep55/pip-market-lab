"""Loopback-only, read-only dashboard. No order, file-browsing or configuration API."""
from __future__ import annotations

import json
import math
import os
import socket
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from agents.strength import MARKET, ORIGINAL, REQUIRED, qualified
from core.followups import public_followups
from core.limits import BUDGET, Limits
from core.models import AGENTS, APPROVALS
from core.quote_monitor import timeout_detail, validated_monitor
from core.review_summary import public_summary
from core.voting_engine import tally
from core.storage import encode, fingerprint, read, write
from dashboard.approval_archive import ApprovalArchive
from dashboard.approval_prices import prices_after_approval
from dashboard.execution_notes import last_block
from dashboard.health import (COVERAGE, SUMMARY_SOURCES, browser_limits, diagnostic, display_source,
                              entry_cap, entry_flags_clear, fresh, guarded, guardian_matches, legacy_roles,
                              market_screen, market_stamp, market_strategy, positive_pid, prior_budget,
                              review_context, risk_profile, roster_labels, source_summary, strategy_matches,
                              wallet_label)
from dashboard.observations import observations
from data.cost_preview import project_cost
from data.public_links import token_links

WEB = Path(__file__).with_name("web")
ASSETS = {
    "/": ("markets.html", "text/html; charset=utf-8"),
    "/markets": ("markets.html", "text/html; charset=utf-8"),
    "/markets.css": ("markets.css", "text/css; charset=utf-8"),
    "/markets.js": ("markets.js", "text/javascript; charset=utf-8"),
    "/wallet": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/decision_review.js": ("decision_review.js", "text/javascript; charset=utf-8"),
    "/decision_review.css": ("decision_review.css", "text/css; charset=utf-8"),
    "/benchmark": ("benchmark.html", "text/html; charset=utf-8"),
    "/benchmark.css": ("benchmark.css", "text/css; charset=utf-8"),
    "/benchmark.js": ("benchmark.js", "text/javascript; charset=utf-8"),
    "/funding": ("funding.html", "text/html; charset=utf-8"),
    "/funding.css": ("funding.css", "text/css; charset=utf-8"),
    "/funding.js": ("funding.js", "text/javascript; charset=utf-8"),
    "/manrope.woff2": ("manrope.woff2", "font/woff2"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
}
CSP = ("default-src 'none'; style-src 'self' 'unsafe-inline'; font-src 'self'; "
       "connect-src 'self'; img-src 'self' data:; script-src 'self'; frame-ancestors 'none'; "
       "base-uri 'none'; form-action 'none'")

_TOTALS = "scans approved entries vetoes errors previews"
_WORKER = ("pid heartbeat state restarts ballots errors last_vote last_at last_symbol "
           "last_mint last_source last_pid started_at last_restart")
_STATUS = ("cycle at run_id mode paper interval pid fault_streak feed_outages "
           "risk_outage phase progress_at scan_started_at next_scan_at")
_SUPERVISOR = ("at started_at worker_pid pid state run_id restarts message cycle equity "
               "positions halt_until online voted voter_restarts guardian_pid guardian_id")
_GUARDIAN = "at started_at state pid supervisor_pid restarts message"
_PORTFOLIO = ("mode execution equity cash budget realized unrealized halt_until message "
              "as_of capital lamports funded pending cash_usd usdc_price sol_price authorized "
              "armed connected halt_policy protective_stops_active trading_pnl "
              "external_debits_usd external_usdc_raw external_lamports")
_SCAN = ("at mint symbol cycle price yes action amount approved entered source token_program "
         "mint_check change_5m liquidity_usd volume_5m")
_SOURCES = (*"DexScreener GeckoTerminal Held BTC SOL RugCheck Jupiter GMGN Market Preview".split(),
            *SUMMARY_SOURCES)


def _public(row, fields: str) -> dict:
    """Project known scalar fields, excluding nested payloads and debug metadata."""
    if not isinstance(row, dict):
        return {}
    result = {k: row[k] for k in fields.split() if k in row and
              (row[k] is None or type(row[k]) in (str, int, bool)
               or type(row[k]) is float and math.isfinite(row[k]))}
    for key in ("reason", "message", "action", "mint_check", "token_program"):
        if isinstance(result.get(key), str):
            result[key] = diagnostic(result[key], row.get("agent"))
    return result


def _records(rows) -> list:
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _account(row: dict, profile: Limits | None, real: bool) -> dict:
    view = _public(row, _PORTFOLIO)
    if profile is None:
        view.update(risk_unverified=True, armed=None, protective_stops_active=None,
                    message="Risk profile unverified. Check the signer locally.")
        if prior_budget(row):
            view.update(prior_budget=True, budget=float(BUDGET),
                        message="Prior budget snapshot. Check the signer locally.")
    elif real:
        # Only publish validated metadata. Browser input cannot choose the profile.
        view["risk_mode"] = profile.mode
        if row.get("authorized") is True and row.get("entry_strategy") in (ORIGINAL, MARKET):
            view["entry_strategy"] = row["entry_strategy"]
        if row.get("armed") is True and not entry_flags_clear(row):
            view.update(armed=None, message="Entry status unverified. Check the signer locally.")
        cap = entry_cap(row, profile)
        if cap is not None:
            view["entry_cap"] = float(cap)
    if "wallet" in row:
        view["wallet"] = wallet_label(row["wallet"])
    if "last_external_debit" in row:
        view["last_external_debit"] = _public(
            row.get("last_external_debit"), "at usd usdc_raw lamports") or None
    if "positions" in row:
        view["positions"] = [
            _public(pos, "mint symbol cost price entry pnl value stale tier qty program")
            for pos in _records(row["positions"])[:3]]
    if "stale" in row:
        view["stale"] = [mint for mint in row["stale"] if isinstance(mint, str)] if isinstance(row["stale"], list) else []
    if "history" in row:
        history = []
        for item in _records(row["history"])[-256:]:
            fill = _public(item, "at mint symbol action price amount pnl usdc_raw halted_stop")
            if not isinstance(fill.get("action"), str):
                continue
            # A stable local identifier avoids publishing a wallet-linked chain signature.
            unique = item.get("signature")
            fill["fill_id"] = fingerprint({"sig": unique} if isinstance(unique, str) else fill)[:24]
            history.append(fill)
        view["history"] = history
    if "equity_curve" in row:
        view["equity_curve"] = [_public(point, "at equity trading_pnl external_debits_usd")
                                for point in _records(row["equity_curve"])]
    return view


def _vote_path(row: dict) -> dict | None:
    """Recount a complete current ballot. Display data can never reach the signer."""
    market = market_strategy(row)
    if (row.get("roster") not in (ORIGINAL, MARKET) or row.get("faults") or
            len(row["votes"]) != len(AGENTS) or type(row.get("yes")) is not int or
            market and (row.get("source") != "live" or not market_stamp(row)
                        or row.get("faults") != [] or row.get("entered") is not False)):
        return None
    decision = tally(row["votes"])
    if (decision.faults or row["yes"] != decision.yes
            or row["vetoes"] != list(decision.vetoes)
            or row.get("approved") is not (qualified(decision) if market else decision.approved)):
        return None
    by_name = {v["agent"]: v for v in decision.votes}
    reference = (row.get("reference_only") is True
                 or "No verified wallet session" in by_name["POSITION_SIZER"]["reason"])
    if reference and any(by_name[name]["vote"] == "YES" for name in
                         ("POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER")):
        return None
    if market:
        return {"required_no": [name for name in AGENTS if name in REQUIRED and by_name[name]["vote"] == "NO"],
                "needed": max(0, APPROVALS - decision.yes), "vetoed": bool(decision.vetoes),
                "watches_only": reference}
    social = {"X_SENTIMENT": "x_coverage", "TG_SCANNER": "tg_coverage"}
    social_yes = sum(by_name[name]["vote"] == "YES" for name in social)
    missing = [name for name, field in social.items()
               if row.get(field) is False and by_name[name]["vote"] == "NO"
               and by_name[name]["confidence"] == 0]
    return {"other_yes": decision.yes - social_yes, "social_yes": social_yes,
            "missing_social": missing, "max_with_social": decision.yes + len(missing),
            "needed": max(0, APPROVALS - decision.yes), "vetoed": bool(decision.vetoes),
            "watches_only": reference}


def _scan(row: dict) -> dict | None:
    votes, vetoes = row.get("votes"), row.get("vetoes")
    if (not isinstance(votes, list) or not all(isinstance(v, dict) for v in votes)
            or not isinstance(vetoes, list) or not all(isinstance(v, str) for v in vetoes)):
        return None
    result = _public(row, _SCAN)
    market = market_strategy(row)
    if row.get("roster") in (ORIGINAL, MARKET):
        result["roster"] = row["roster"]
    if market and market_stamp(row):
        result["market_at"] = row["market_at"]
    result.update(review_context(row))
    for prefix in (*COVERAGE, "social"):
        if market and prefix in ("x", "tg", "dev", "social"):
            continue
        key = prefix + "_coverage"
        if type(row.get(key)) is bool:
            result[key] = row[key]
        key = prefix + "_status"
        if prefix in COVERAGE and (detail := source_summary(row.get(key), COVERAGE[prefix])):
            result[key] = detail
    # Revalidate saved links. Only already-canonical spellings are displayable.
    links = {} if market else token_links([{"type": "x", "url": row.get("x_link")},
                                          {"type": "telegram", "url": row.get("tg_link")}])
    for key, link in links.items():
        if link and link == row.get(key):
            result[key] = link
    if legacy_roles(row):
        result["legacy_roles"] = True
    elif row.get("faults", []) == [] and (path := _vote_path(row)) is not None:
        result["vote_path"] = path
        if path["watches_only"] is False:
            result.update(project_cost(row))
    result["votes"] = [_public(v, "agent vote confidence reason") for v in votes]
    result["vetoes"] = [diagnostic(v) for v in vetoes]
    faults = row.get("faults", [])
    if isinstance(faults, list) and all(isinstance(v, str) and v.strip() for v in faults):
        result["faults"] = [diagnostic(v) for v in faults]
    else:
        result["faults"] = ["Unverified fault record"]
    result["market_screen"] = market_screen(row)
    if market and "vote_path" not in result:
        # Keep the individual readings visible without promoting a stale or inconsistent approval.
        result.update(approved=False, entered=False, action="Unverified ballot. Entry blocked.")
        if not result["faults"]:
            result["faults"] = ["Unverified market ballot"]
        result["market_screen"].update(met=False, reason="Unverified ballot")
    return result


def _status(row: dict) -> dict:
    view = _public(row, _STATUS)
    market = market_strategy(row)
    if row.get("roster") in (ORIGINAL, MARKET):
        view["roster"] = row["roster"]
    if "role_labels" in row or "workers" in row or "scans" in row:
        # Never display user-supplied aliases or extra fields in the role registry.
        view["role_labels"] = roster_labels(row)
    real = row.get("paper") is False
    profile = risk_profile(row.get("portfolio"))
    if real:
        view["limits"] = browser_limits(profile)
    if real and not market and profile is not None and (stats := public_summary(row.get("review_summary"))):
        view["review_summary"] = stats
    if real and not market and profile is not None and (follow := public_followups(row.get("followups"))):
        view["followups"] = follow
    if isinstance(row.get("portfolio"), dict):
        view["portfolio"] = _account(row["portfolio"], profile, real)
        if not strategy_matches(row):
            view["portfolio"].update(armed=None, message="Entry strategy unverified. Check the signer locally.")
    if "sources" in row:
        view["sources"] = {}
        if isinstance(row["sources"], dict):
            for key in _SOURCES:
                if not display_source(row, key):
                    continue
                if detail := source_summary(row["sources"].get(key), key):
                    view["sources"][key] = detail
            if "RugCheck" in view["sources"] and (detail := timeout_detail(row["sources"])):
                view["sources"]["RugCheck detail"] = detail
    if "totals" in row:
        view["totals"] = _public(row["totals"], _TOTALS)
    if "scans" in row:
        view["scans"] = [scan for value in _records(row["scans"])
                         if market_strategy(value) == market and (scan := _scan(value))]
        if real and profile is None:
            view["scans"] = []
        if real and profile is not None and (monitor := validated_monitor(row)):
            if len(view["scans"]) == len(row["scans"]):
                view["quote_monitor"] = monitor
    for key, fields in (("workers", _WORKER), ("agents", "ok faults last")):
        if isinstance(row.get(key), dict):
            view[key] = {name: _public(row[key][name], fields) for name in AGENTS if name in row[key]}
    return view


def _market(row: dict) -> dict:
    view = _public(row, "at source")
    if isinstance(row.get("charts"), dict):
        view["charts"] = {
            symbol: [bar[:6] for bar in bars if isinstance(bar, list) and len(bar) >= 5 and
                     all(type(n) in (int, float) and -1e70 < n < 1e70 for n in bar[:6])]
            for symbol, bars in row["charts"].items() if symbol in ("BTC", "SOL") and isinstance(bars, list)}
    return view


def recent(state: Path, count: int = 80) -> list[dict]:
    """Read the tail only. Never return addresses of wallets, keys or full raw reports."""
    records = []
    for name in ("decisions.jsonl", "decisions.1.jsonl"):
        try:
            with (state / name).open("rb") as handle:
                size = handle.seek(0, os.SEEK_END)
                start = max(0, size - 650_000)
                handle.seek(start)
                if start:
                    handle.readline()
                lines = handle.read().splitlines()
        except OSError:
            continue
        for row in reversed(lines):
            try:
                d = json.loads(row)
            except (ValueError, RecursionError):
                continue
            if not isinstance(d, dict) or d.get("event") not in ("buy", "skip", "approval") or d.get("source") != "live":
                continue
            data = _scan(d)
            if not data:
                continue
            ev = d["evidence"] if isinstance(d.get("evidence"), dict) else {}
            values = _public(ev, "change_5m liquidity_usd volume_5m")
            data.update((k, values.get(k)) for k in ("change_5m", "liquidity_usd", "volume_5m"))
            records.append(data)
            if len(records) >= count:
                return records
    return records


def snapshot(state: Path) -> dict:
    """Return public heartbeats and historical votes. Never expose wallet files."""
    status = _status(read(state / "status.json"))
    wallet = status.get("portfolio", {})
    if (status.get("mode") == "live" and status.get("paper") is False
            and wallet.get("pending") is False and not wallet.get("risk_unverified")):
        note = last_block(state, time.time())
        if note and not any(type(f.get("at")) in (int, float) and f["at"] >= note["at"]
                            for f in wallet.get("history", [])):
            status["execution_note"] = note
    original = read(state / "supervisor.json")
    supervisor = _public(original, _SUPERVISOR)
    if "totals" in original:
        supervisor["totals"] = _public(original["totals"], _TOTALS)
    guardian = read(state / "guardian.json")
    result = {"status": status, "supervisor": supervisor}
    if guardian or guarded(supervisor):
        result["guardian"] = _public(guardian, _GUARDIAN)
        now = time.time()
        result["guardian"]["linked"] = (fresh(original.get("at"), now)
                                          and original.get("state") in ("starting", "running", "restarting")
                                          and guardian_matches(original, guardian, now))
    return result


def handler(state: Path, spot=None):
    archive = ApprovalArchive(state, _scan)
    price_lock = threading.Lock()
    price_cache = None
    price_expires = 0.0

    def price_body() -> bytes:
        # Isolated from status and ballot polling. Only opening a saved
        # approval requests the local post-vote price history.
        nonlocal price_cache, price_expires
        with price_lock:
            if price_cache is None or time.monotonic() >= price_expires:
                body = encode(prices_after_approval(state, _scan)).encode()
                if len(body) > 32 * 1024:
                    raise ValueError("Oversized price summary")
                price_cache = body
                price_expires = time.monotonic() + 25
            return price_cache

    # Coalesce simultaneous benchmark refreshes for this state directory only.
    # The five-second status poll never reads the decision segments or waits here.
    observation_lock = threading.Lock()
    cached: bytes | None = None
    cached_roster = None
    expires = 0.0

    def observation_body() -> bytes:
        nonlocal cached, cached_roster, expires
        with observation_lock:
            roster = MARKET if market_strategy(read(state / "status.json")) else ORIGINAL
            if cached is None or cached_roster != roster or time.monotonic() >= expires:
                history = observations(state, roster=MARKET) if roster == MARKET else observations(state)
                body = encode(dict(history, roster=MARKET) if roster == MARKET else history).encode()
                if len(body) > 16 * 1024:
                    raise ValueError("Oversized observation summary")
                cached = body
                cached_roster = roster
                expires = time.monotonic() + 55
            return cached

    class Reader(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def setup(self):
            super().setup()
            self.connection.settimeout(5)

        def do_GET(self):
            port = self.server.server_port
            hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
            if (self.headers.get("Host") not in hosts or
                    self.headers.get("Sec-Fetch-Site") == "cross-site" and self.path != "/" or
                    self.headers.get("Origin") not in {None, *(f"http://{s}" for s in hosts)}):
                return self.send_error(403)
            try:
                path = urlsplit(self.path).path
            except ValueError:
                return self.send_error(400)
            mime = "application/json; charset=utf-8"
            try:
                if path == "/api/teams":
                    body = (spot.body() if spot is not None else
                            b'{"state":"offline","research":true,"trading":false,"teams":[]}')
                elif path == "/api/status":
                    body = encode(snapshot(state)).encode()
                elif path == "/api/market":
                    body = encode(_market(read(state / "market.json"))).encode()
                elif path == "/api/decisions":
                    decisions = {"rows": recent(state)}
                    if passed := archive.rows():
                        decisions["passed"] = passed
                    body = encode(decisions).encode()
                elif path == "/api/observations":
                    body = observation_body()
                elif path == "/api/approval-prices":
                    body = price_body()
                elif path in ASSETS:
                    name, mime = ASSETS[path]
                    body = (WEB / name).read_bytes()
                else:
                    return self.send_error(404)
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Security-Policy", CSP)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (ConnectionError, TimeoutError):
                return
            except (OSError, ValueError):
                self.send_error(503)

    return Reader


class DashboardServer(ThreadingHTTPServer):
    """Windows SO_REUSEADDR can silently take over a different Pip dashboard."""

    allow_reuse_address = os.name != "nt"
    allow_reuse_port = False

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


@contextmanager
def serve_dashboard(state: Path, *, ports=range(8765, 8776), watch_spot=False):
    server = None
    spot = None
    if watch_spot:
        # Only explicit startup of the desktop guardian requests public data.
        # A missing optional module must never stop the Solana supervisor.
        try:
            from dashboard.spot_watch import SpotWatch
            spot = SpotWatch(state.parent / "spot-research")
        except Exception:
            pass
    for port in ports:
        if type(port) is not int or not 8765 <= port <= 8775:
            raise ValueError("Invalid dashboard port")
        try:
            server = DashboardServer(("127.0.0.1", port), handler(state, spot) if spot else handler(state))
            break
        except OSError:
            continue
    if not server:
        # Dashboard availability cannot block risk controls.
        write(state / "ui.json", {"port": None, "pid": os.getpid()})
        yield None
        return
    with server:
        thread = threading.Thread(target=server.serve_forever, name="Local dashboard", daemon=True)
        thread.start()
        try:
            write(state / "ui.json", {"port": server.server_port, "pid": os.getpid()})
            if spot is not None:
                try:
                    spot.start()
                except (RuntimeError, OSError):
                    spot.close()
            yield server.server_port
        finally:
            if spot is not None:
                spot.close()
            server.shutdown()
            thread.join(timeout=3)


def dashboard_url(state: Path) -> str | None:
    ui, supervisor = read(state / "ui.json"), read(state / "supervisor.json")
    port, owner, now = ui.get("port"), ui.get("pid"), time.time()
    if (type(port) is not int or not 8765 <= port <= 8775 or not positive_pid(owner)
            or not positive_pid(supervisor.get("pid")) or not fresh(supervisor.get("at"), now)
            or supervisor.get("state") not in ("starting", "running", "restarting")):
        return None
    if guarded(supervisor):
        if (owner != supervisor.get("guardian_pid")
                or not guardian_matches(supervisor, read(state / "guardian.json"), now)):
            return None
    elif owner != supervisor["pid"]:
        return None
    return f"http://127.0.0.1:{port}/"
