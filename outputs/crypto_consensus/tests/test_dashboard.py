import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rich.cells import cell_len
from rich.console import Console

from core.models import AGENTS, ROLE_NAMES
from dashboard.cli_monitor import monitor, render


NOW = 1_800_000_000


def snapshot():
    first = dict(
        symbol="WAVE", mint="111116AFG7741111111111111111I8888", price=0.000016232,
        yes=11, approved=False, amount=.50, source="live", vetoes=["RUG_GUARD"],
        faults=[], action="Rejected by RUG_GUARD",
        votes=[dict(agent=a, vote="NO" if a == "RUG_GUARD" else "YES", confidence=85,
                    reason="Mint authority is active" if a == "RUG_GUARD"
                    else "Within the position and market limits") for a in AGENTS],
    )
    second = dict(first, symbol="TIDE", vetoes=[], faults=["Timeout at X_SENTIMENT"],
                  action="Agent timeout", yes=9, source="mock",
                  votes=[dict(agent=a, vote="YES" if i < 9 else "NO", confidence=93,
                              reason="Other candidate") for i, a in enumerate(AGENTS)])
    return dict(
        at=NOW, mode="live", phase="watching", cycle=227, interval=45,
        portfolio=dict(cash=9.12, equity=10.12, realized=-0.03, unrealized=0.15,
                       positions=[dict(mint="abc", symbol="SPRAY", entry=.00217,
                                       price=.00263, qty=380.22, pnl=0.15)],
                       history=[dict(at=NOW-400, symbol="SHELL", action="Hard stop", pnl=-0.03)],
                       halt_until=0, stale=[]),
        sources=dict(DexScreener="3 pairs", RugCheck="2 reports", Kraken="BTC + SOL"),
        events=["Scan completed"], scans=[first, second],
        totals=dict(scans=213, approved=2, vetoes=12, entries=2, errors=1),
        supervisor=dict(at=NOW, worker_pid=220, restarts=2, state="running",
                        message="Worker active"),
    )


def view(data, width=80, height=25, now=NOW):
    buffer = io.StringIO()
    terminal = Console(file=buffer, width=width, height=height, color_system=None)
    terminal.print(render(data, width=width, height=height, now=now))
    return buffer.getvalue()


class TerminalTests(unittest.TestCase):
    def test_watch_only_has_a_spending_limit_but_no_balance_or_demo_records(self):
        data = snapshot()
        data.update(paper=False, portfolio=dict(
            equity=None, cash=None, realized=None, unrealized=None, positions=[], history=[],
            halt_until=0, armed=False, wallet="", budget=10, message="No wallet configured"))
        data["scans"][0].update(approved=True, yes=12, vetoes=[], action="Observe only")
        for width, height in ((80, 24), (80, 25), (130, 44)):
            screen = view(data, width, height, now=NOW + 6)
            self.assertLessEqual(len(screen.splitlines()), height)
            for item in ("REAL MARKET / WATCH ONLY", "Spending limit $10.00", "Wallet not connected",
                         "Balances unavailable", "No wallet configured", "Swaps disabled", "WAVE"):
                self.assertIn(item, screen)
            for item in ("PAPER", "paper", "APPROVED", "Cash $", "Equity $", "TIDE",
                         "AUTOMATIC SWAPS", "MOCK", "$8.50 floor  Armed", "Size $0.50"):
                self.assertNotIn(item, screen)

    def test_mainnet_has_separate_real_balances_and_no_paper_cost_basis(self):
        data = snapshot()
        data["paper"] = False
        data["portfolio"].update(armed=True, budget=10, wallet="12345PUBLICADDRESS6789",
                                 message="Wallet active")
        data["portfolio"]["history"].append(dict(symbol="SIMULATED", source="mock"))
        screen = view(data, 125, 38)
        for item in ("AUTOMATIC SWAPS · MAINNET", "$10.12", "$9.12", "12345...6789",
                     "Wallet active", "Spending limit $10.00", "SHELL", "SPRAY"):
            self.assertIn(item, screen)
        for item in ("PAPER", "paper", "Net +$0.12", "WATCH ONLY", "SIMULATED", "TIDE"):
            self.assertNotIn(item, screen)
        data["portfolio"].update(history=[])
        self.assertIn("No live fills recorded", view(data))
        data["portfolio"]["armed"] = "true"
        self.assertIn("WATCH ONLY", view(data))

    def test_worker_heartbeats_are_independent_of_votes(self):
        data = snapshot()
        self.assertNotIn("Workers 12/12", view(data))
        data["workers"] = workers = {
            name: dict(pid=33001+i, state="ready", heartbeat=NOW, ballots=7, errors=0)
            for i, name in enumerate(AGENTS)}
        workers["X_SENTIMENT"].update(state="voting", heartbeat=NOW-8)
        workers["WHALE_TRACKER"].update(heartbeat=NOW+5)
        screen = view(data, 125, 35)
        for bit in ("Workers 12/12  HEALTHY", "33001", "33012", "Ballots 84",
                    "VOTING", "11/12 YES", "VETO Rug Filter", "Mint authority is active"):
            self.assertIn(bit, screen)
        workers["X_SENTIMENT"]["heartbeat"] -= .01
        workers["WHALE_TRACKER"]["heartbeat"] += .01
        workers["RUG_GUARD"].update(state="restarting")
        workers["MIGRATION"].update(pid=0)
        workers["SNIPER_EXEC"].update(pid=None)
        workers["POSITION_SIZER"].update(state="stopped")
        del workers["EXIT_MANAGER"]
        workers["UNKNOWN"] = dict(state="ready", pid=99999, heartbeat=NOW)
        for w, h in ((80, 24), (80, 25), (96, 30), (124, 38)):
            with self.subTest(width=w, height=h):
                screen = view(data, w, h)
                self.assertIn("Workers 5/12  DEGRADED", screen)
                self.assertIn("Mint authority is active", screen)
                self.assertIn("11/12 YES", screen)
                self.assertNotIn("99999", screen)
                self.assertLessEqual(len(screen.splitlines()), h)
                if w >= 110:
                    for state in ("RESTARTING", "STALE", "NO PID", "STOPPED", "UNKNOWN"):
                        self.assertIn(state, screen)

    def test_compact_and_wide_frames(self):
        for w, h in ((80, 24), (80, 25), (100, 30), (130, 44)):
            with self.subTest(width=w, height=h):
                screen = view(snapshot(), w, h)
                self.assertLessEqual(len(screen.splitlines()), h)
                self.assertTrue(all(cell_len(row) <= w for row in screen.splitlines()))
                self.assertTrue(all(ROLE_NAMES[a] in screen for a in AGENTS))
                for text in ("PAPER", "LIVE FEED", "WAVE", "11/12 YES", "VETO Rug Filter",
                             "Mint authority is active", "85%", "$10.12", "$9.12",
                             "-$0.03", "+$0.15", "SHELL", "SPRAY", "Pulse 0s", "Restarts 2"):
                    self.assertIn(text, screen)
                self.assertNotIn("Other candidate", screen)

    def test_rotates_vote_card_without_mixing_candidates(self):
        screen = view(snapshot(), now=NOW+6)
        self.assertIn("MOCK FALLBACK", screen)
        self.assertIn("MOCK  2/2  TIDE", screen)
        self.assertIn("9/12 YES", screen)
        self.assertIn("FAULT", screen)
        self.assertIn("Other candidate", screen)
        self.assertNotIn("Mint authority is active", screen)

    def test_equity_history_uses_dollar_values_and_stays_compact(self):
        data = snapshot()
        data["portfolio"]["equity_curve"] = [
            {"equity": n} for n in [10, 9.54, 10.07, 10.21, 10.12]]
        screen = view(data, 112, 38)
        self.assertIn("Low $9.54", screen)
        self.assertIn("High $10.21", screen)
        self.assertIn("Net +$0.12", screen)
        self.assertLessEqual(len(view(data).splitlines()), 25)

    def test_breaker_and_stale_heartbeats(self):
        data = snapshot()
        data["portfolio"].update(equity=8.50, halt_until=0)
        self.assertIn("$8.50 floor  Armed", view(data))
        data["portfolio"].update(equity=8.49)
        self.assertIn("HALT", view(data))
        data["portfolio"].update(equity=8.49, halt_until=NOW+3600, stale=["abc"])
        data["sources"]["Backup"] = "HTTP 503"
        screen = view(data, 100, 34, NOW + 150)
        for text in ("HALT", "1 stale mark", "Supervisor  STALE",
                     "STALE  2m 30s ago", "HTTP 503"):
            self.assertIn(text, screen)

    def test_invalid_and_malicious_strings_are_literal(self):
        data = snapshot()
        data["scans"][0]["symbol"] = "\x1b[31m\nSEC\x07\t"
        data["scans"][0]["votes"][0]["reason"] = "[red]printed[/red]\r👀\u202e\x1b[2J"
        data["portfolio"]["equity"] = float("inf")
        data["portfolio"]["history"][0]["at"] = 1e100
        screen = view(data)
        self.assertLessEqual(len(screen.splitlines()), 25)
        self.assertNotIn("\x1b", screen)
        self.assertNotIn("\u202e", screen)
        self.assertNotIn("\x07", screen)
        self.assertIn("[red]printed[/red]", screen)
        self.assertNotIn("inf", screen)

    def test_long_veto_uses_spare_rows_with_other_content_bounded(self):
        data = snapshot()
        data["scans"][0]["votes"][2]["reason"] = (
            "Excessive holder concentration, freeze authority, unlocked liquidity, suspicious deployer")
        data["portfolio"]["positions"] *= 3
        data["portfolio"]["history"] *= 20
        data["events"] *= 3
        screen = view(data, 80, 36)
        self.assertIn("deployer", screen)
        self.assertLessEqual(len(screen.splitlines()), 36)

    def test_single_read_with_missing_or_partial_snapshot(self):
        with tempfile.TemporaryDirectory() as path:
            folder = Path(path)
            for snapshot_text in (None, "{", "null", json.dumps(snapshot())):
                if snapshot_text is not None:
                    (folder / "status.json").write_text(snapshot_text, encoding="utf-8")
                buffer = io.StringIO()
                with patch("dashboard.cli_monitor.Console",
                           return_value=Console(file=buffer, width=80)):
                    monitor(folder, once=True)
                self.assertIn("PAPER", buffer.getvalue())
                self.assertIn("No heartbeat on file", buffer.getvalue())

    def test_keyboard_interrupt_exits_only_the_monitor(self):
        with tempfile.TemporaryDirectory() as path, patch("dashboard.cli_monitor.Live") as live:
            with patch("dashboard.cli_monitor.time.sleep", side_effect=KeyboardInterrupt):
                monitor(Path(path))
            live.return_value.__enter__.return_value.update.assert_called_once()
            self.assertEqual(list(Path(path).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
