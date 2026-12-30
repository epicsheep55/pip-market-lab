"""Local report generation needs no browser or market data."""
import base64
import hashlib
import re
import unittest
from html.parser import HTMLParser
from unittest.mock import patch

from core.models import AGENTS, ROLE_NAMES
from dashboard.report import report_html


NOW = 1_800_000_000


class Tags(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.tags, self.ids = [], {}
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        props = dict(attrs)
        if "id" in props:
            self.ids[props["id"]] = props


def example():
    scans = []
    for i, symbol in enumerate(("TIDE", "KITE", "WIND")):
        veto = ("RUG_GUARD", "MACRO_CHIEF", None)[i]
        votes = [{"agent": name, "vote": "NO" if name == veto else "YES",
                  "reason": f"{name} checked {symbol}", "confidence": 92} for name in AGENTS]
        scans.append({"symbol": symbol, "mint": "x" * 32, "price": .00038, "votes": votes,
                      "vetoes": [veto] if veto else [], "yes": 11 if veto else 12, "source": "live",
                      "approved": not veto, "entered": not veto, "action": "Blocked" if veto else "Bought"})
    return ({"phase": "watching", "mode": "live", "at": NOW, "interval": 60, "cycle": 16,
             "scans": scans, "sources": {"Auxiliary": "1 tape / 0 dev / 0 social"},
             "events": ["Bought WIND"], "totals": {"scans": 48, "entries": 1, "vetoes": 30, "errors": 2},
             "portfolio": {"equity": 10.10, "cash": 9.00, "realized": -0.03,
                           "unrealized": 0.13, "halt_until": 0,
                           "positions": [{"symbol": "WIND", "price": .00038, "entry": .00034,
                                          "value": 1.10, "pnl": 0.13}],
                           "history": [{"at": NOW - 900, "action": "HARD_STOP", "symbol": "EAST",
                                        "amount": 0.97, "pnl": -0.03}],
                           "equity_curve": [{"equity": n} for n in [10, 9.97, 10.10]]}},
            {"state": "running", "at": NOW - 2, "message": "12/12 responsive", "restarts": 2})


class ReportTests(unittest.TestCase):
    def setUp(self):
        timer = patch("dashboard.report.time.time", return_value=NOW)
        timer.start()
        self.addCleanup(timer.stop)
        self.status, self.sup = example()

    def test_every_vote_has_own_reason_and_correct_token(self):
        page = report_html(self.status, self.sup)
        self.assertEqual(Tags(page).tags.count("details"), 36)
        for agent in AGENTS:
            self.assertIn(f'data-agent="{agent}">{ROLE_NAMES[agent]}', page)
            for token in ("TIDE", "KITE", "WIND"):
                self.assertIn(f"{agent} checked {token}", page)
        self.assertEqual(page.count(">NO · VETO</span>"), 2)
        self.assertEqual(page.count("11/12"), 2)
        self.assertIn("PAPER BUY", page)
        self.assertIn("PAPER ONLY", page)
        self.assertIn("MARKET FEED", page)
        self.assertIn("0 dev / 0 social", page)
        self.assertIn('class="caution"', page)
        self.assertIn("12/12 responsive", page)
        self.assertIn("2s ago", page)

    def test_account_marks_and_exit_records(self):
        page = report_html(self.status, self.sup)
        for value in ("$10.10", "+$0.10", "$9.00", "+$0.13", "−$0.03", "$1.10",
                      "3 marks, low $9.97, high $10.10", "HARD STOP", "EAST", "$0.97"):
            self.assertIn(value, page)

    def test_equity_must_be_strictly_below_the_floor_for_the_breaker(self):
        self.status["portfolio"].update(equity=8.50, halt_until=0)
        self.assertNotIn("Trading halted", report_html(self.status, self.sup))
        self.status["portfolio"]["equity"] = 8.49
        self.assertIn("Trading halted", report_html(self.status, self.sup))

    def test_watch_only_has_no_implied_funding_or_demo_records(self):
        self.status.update(paper=False, events=[], portfolio=dict(
            armed=False, wallet="", budget=10, equity=None, cash=None, realized=None,
            unrealized=None, history=[], positions=[], halt_until=0,
            message="No wallet connected <waiting>"))
        self.status["scans"][2].update(source="mock", symbol="FICTIONAL")
        page = report_html(self.status, self.sup)
        self.assertIn("REAL MARKET / WATCH ONLY", page)
        self.assertIn("Spending limit $10.00", page)
        self.assertEqual(page.count("$10.00"), 1)
        self.assertIn("Wallet not connected", page)
        self.assertIn("No wallet connected &lt;waiting&gt;", page)
        self.assertIn("Balance unavailable", page)
        self.assertIn("Available cash</dt><dd>—</dd>", page)
        self.assertIn("Automatic execution disabled", page)
        self.assertEqual(Tags(page).tags.count("details"), 24)
        for value in ("paper", "automatic swaps", "simulated usd", "fictional", "demo", "mock",
                      "trading halted", "since start"):
            self.assertNotIn(value, page.lower())
        self.status["portfolio"].update(armed="true", wallet="ABCDE" * 8)
        page = report_html(self.status, self.sup)
        self.assertIn("REAL MARKET / WATCH ONLY", page)
        self.assertIn("ABCDEA…ABCDE", page)
        self.assertNotIn("Wallet not connected", page)

    def test_mainnet_uses_real_position_and_profit_labels(self):
        self.status["paper"] = False
        self.status["portfolio"].update(armed=True, wallet="Abcd" * 10, budget=10,
                                         equity=10.80, message="Authorized")
        page = report_html(self.status, self.sup)
        for value in ("AUTOMATIC SWAPS · MAINNET", "AbcdAb…dAbcd", "Spending limit $10.00",
                      "Account equity", "$10.80", "Net PnL", "+$0.10", "Swap history",
                      "HARD STOP", ">BUY</small>", "Authorized"):
            self.assertIn(value, page)
        for value in ("paper", "watch only", "simulated", "wallet not connected", "+$0.80"):
            self.assertNotIn(value, page.lower())

    def test_measured_worker_status_requires_pid_state_and_recent_heartbeat(self):
        self.status["workers"] = workers = {
            name: {"state": "ready", "pid": 18200 + i, "heartbeat": NOW - 1, "restarts": 2,
                   "ballots": 81, "errors": 3, "last_vote": "YES", "last_symbol": "PINE",
                   "last_at": NOW - 15} for i, name in enumerate(AGENTS)
        }
        workers["X_SENTIMENT"].update(state="voting", heartbeat=NOW - 8)
        workers["RUG_GUARD"]["heartbeat"] = NOW + 5
        page = report_html(self.status, self.sup)
        self.assertIn(">12/12 responsive</span>", page)
        self.assertIn(">VOTING</span>", page)
        self.assertIn("PINE · YES", page)
        self.assertIn("Heartbeat UTC", page)
        self.assertIn(">2</td>", page)
        self.assertIn(">81</td>", page)
        self.assertIn('class="down">3</td>', page)
        for i, agent in enumerate(AGENTS):
            self.assertIn(f'data-worker="{agent}"', page)
            self.assertIn(f'<code>{18200 + i}</code>', page)
        workers["X_SENTIMENT"].update(heartbeat=NOW - 8.1, last_symbol='<script>never()</script>')
        workers["RUG_GUARD"]["heartbeat"] = NOW + 5.1
        workers["WHALE_TRACKER"]["pid"] = None
        workers["MACRO_CHIEF"]["pid"] = 0
        workers["EXIT_MANAGER"]["pid"] = True
        workers["DEV_WATCHER"]["state"] = "restarting"
        workers["VOLUME_ANALYST"]["state"] = "starting"
        workers["TG_SCANNER"]["state"] = "offline"
        workers["MIGRATION"]["state"] = "stopped"
        del workers["LIQUIDITY_WARDEN"]
        workers["UNKNOWN"] = workers["SNIPER_EXEC"]
        page = report_html(self.status, self.sup)
        self.assertIn(">2/12 responsive</span>", page)
        self.assertNotIn("12/12 responsive", page)
        self.assertEqual(page.count(">STALE</span>"), 2)
        self.assertEqual(page.count(">NO PID</span>"), 3)
        self.assertIn(">RESTARTING</span>", page)
        self.assertIn(">UNKNOWN</span>", page)
        self.assertEqual(Tags(page).tags.count("script"), 1)
        self.assertIn("&lt;script&gt;never()", page)
        self.assertIn('href="#voters"', page)
        self.assertEqual(Tags(page).tags.count("details"), 36)

    def test_workers_can_be_inspected_before_any_ballot(self):
        page = report_html({"workers": {}}, self.sup)
        self.assertIn(">0/12 responsive</span>", page)
        self.assertIn("Waiting for the first set of votes", page)
        self.assertNotIn("12/12 responsive", page)
        self.assertIn("voters", Tags(page).ids)
        self.assertNotIn("voters", Tags(report_html({}, {})).ids)

    def test_outages_halt_and_fallback(self):
        self.status["scans"][2]["source"] = "mock"
        self.status["portfolio"].update(stale=["x"], halt_until=NOW + 3600)
        self.status["scans"][0]["faults"] = ["SCOUT: Error"]
        self.sup["at"] = NOW - 41
        self.status["at"] = NOW - 3600
        page = report_html(self.status, self.sup)
        for value in ("STALE", "Stale position", "Trading halted", "Mock preview only", "SCOUT: Error",
                      "Agent fault detected", "MOCK PREVIEW"):
            self.assertIn(value, page)
        self.assertNotIn("PAPER BUY", page)
        self.assertNotIn("12/12 responsive", page)
        for name in ("stale", "worker"):
            self.assertNotIn("hidden", Tags(page).ids[name])

    def test_missing_status_and_stopped_worker(self):
        page = report_html({}, {})
        self.assertIn("Waiting for the first set of votes", page)
        self.assertIn("No heartbeat recorded", page)
        self.assertIn("disabled", Tags(page).ids["expand"])
        self.status["mode"] = "mock"
        self.sup.update(state="stopped", at=NOW - 999)
        page = report_html(self.status, self.sup)
        self.assertIn("STOPPED", page)
        self.assertIn("OFFLINE DEMO", page)
        self.assertIn("hidden", Tags(page).ids["stale"])
        self.assertEqual(Tags(page).ids["state"]["data-watch"], "no")

    def test_safe_text_and_fixed_script(self):
        bad = '" onload="1"><img src=x onerror="alert(1)"></script>\u202e\x00'
        original = report_html(self.status, self.sup)
        self.status["events"] = [bad]
        self.status["sources"] = {bad: bad}
        self.status["scans"][0].update(symbol=bad, mint=bad, action=bad)
        self.status["scans"][0]["votes"][0]["reason"] = bad
        self.status["portfolio"].update(equity=float("nan"), realized=float("inf"))
        self.sup["message"] = bad
        page = report_html(self.status, self.sup)
        tags = Tags(page)
        self.assertNotIn("img", tags.tags)
        self.assertEqual(tags.tags.count("script"), 1)
        self.assertNotIn("\u202e", page)
        self.assertNotIn("\x00", page)
        self.assertNotIn("$nan", page)
        self.assertNotIn("$inf", page)
        self.assertIn("&lt;img", page)
        script = re.search("<script>(.*?)</script>", page, re.S).group(1)
        self.assertIn(f"<script>{script}</script>", original)
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-" + digest + "'", page)
        self.assertIn("default-src 'none'", page)
        self.assertNotIn("fetch(", page)
        self.assertIn("history.replaceState", script)
        self.assertIn("location.reload()", script)
        self.assertIn("elapsed > 30", script)
