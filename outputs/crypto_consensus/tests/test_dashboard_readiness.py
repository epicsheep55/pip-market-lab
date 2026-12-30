"""Read-only mainnet monitoring, independent of a wallet, RPC, or user runtime."""
from __future__ import annotations

import itertools
import json
import shutil
import subprocess
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from core.limits import BALANCE, FIXED
from core.models import AGENTS, VETOES
from core.storage import read, write
from dashboard.health import entry_session, guardian_matches, linked, market_screen, stops_active, trading_result
from dashboard.report import report_html
from dashboard.server import ASSETS, WEB, recent, snapshot, dashboard_url
from tests.test_dashboard import view
from tests.test_server import ballot

NOW = 1_800_000_000
SUPERVISOR = dict(state="running", at=NOW - 2, pid=400, worker_pid=500,
                  guardian_pid=300, guardian_id="new", run_id="active")
GUARDIAN = dict(state="running", at=NOW - 1, pid=300, supervisor_pid=400,
                guardian_id="new", restarts=1)
ACCOUNT = dict(connected=True, authorized=True, armed=False, funded=True,
               halt_until=NOW + 86000, halt_policy="protective_stops", pending=False,
               protective_stops_active=True, as_of=NOW - 8, wallet="W" * 44, equity=8.46)


def monitored():
    scan = ballot(1, token_program="Token-2022", mint_check="Unchecked extensions",
                  quote_check="Not requested", dev_coverage=False, social_coverage=False)
    workers = {
        name: dict(pid=601+i, state="ready", heartbeat=NOW, last_vote="NO",
                   started_at=NOW-20, last_at=NOW-3, last_pid=601+i, ballots=1, errors=0)
        for i, name in enumerate(AGENTS)}
    return dict(pid=500, run_id="active", at=NOW - 3, paper=False, mode="live", cycle=14,
                phase="watching", workers=workers, scans=[scan], portfolio=dict(ACCOUNT),
                sources={"Jupiter": "No quote requested", "GMGN": "Not configured",
                         "Solana mint": "1/1 fetched"})


def balance_snapshot():
    """Synthetic principal and a lower mark to exercise both independent caps."""
    status = monitored()
    status["portfolio"].update(
        risk_mode=BALANCE, budget=10, capital_exact="6.211", capital=6.211, equity=5.876,
        halt_until=0, halt_policy="no_pause", protective_stops_active=False, armed=True,
        stale=[], positions=[])
    return status


class MarketDiagnosticTests(unittest.TestCase):
    def test_wallet_badge_starts_unverified_and_stays_visible_on_small_screens(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        css = (WEB / "app.css").read_text(encoding="utf-8")
        self.assertRegex(html, r'id="mode"[^>]*role="status"[^>]*>Checking<')
        self.assertNotIn('.brand .tag{display:none}', css)
        self.assertIn('id="entryStatus"', html)

    def test_benchmark_is_a_static_local_comparison(self):
        page = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="/benchmark"', page)
        self.assertIn("40,000× benchmark", page)
        self.assertIn("Comparison only", page)
        for suffix, mime in (("", "text/html"), (".js", "text/javascript"), (".css", "text/css")):
            self.assertEqual(ASSETS["/benchmark" + suffix],
                             ("benchmark" + (suffix or ".html"), mime + "; charset=utf-8"))

    def test_external_debits_are_isolated_from_trading_pnl(self):
        view = ACCOUNT | {"equity": 9.50, "capital": 10, "external_debits_usd": .50,
                          "realized": 0, "unrealized": -.50}
        self.assertEqual(trading_result(view), 0)
        self.assertAlmostEqual(trading_result(view | {"equity": 9.80}), .30)
        self.assertEqual(trading_result(view | {"trading_pnl": 9}), 9)
        self.assertEqual(view["equity"], 9.50)
        for change in ({"funded": False}, {"wallet": ""}, {"equity": None},
                       {"capital": 0}, {"trading_pnl": float("nan")},
                       {"external_debits_usd": -.50}):
            self.assertIsNone(trading_result(view | change))

    def test_all_4096_real_ballots_and_any_wallet_result(self):
        template = ballot(4)
        for choices in itertools.product((False, True), repeat=12):
            votes = [{**v, "vote": "YES" if yes else "NO"}
                     for v, yes in zip(template["votes"], choices)]
            vetoes = [a for a, yes in zip(AGENTS, choices) if a in VETOES and not yes]
            row = {**template, "votes": votes, "yes": sum(choices), "vetoes": vetoes}
            before = deepcopy(row)
            diagnostic = market_screen(row)
            self.assertEqual(diagnostic["threshold"], 7)
            market_yes = sum(yes for agent, yes in zip(AGENTS, choices)
                             if agent not in ("POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER"))
            self.assertEqual(diagnostic["yes"], market_yes)
            self.assertEqual(diagnostic["met"], market_yes >= 7 and not vetoes)
            self.assertEqual(row, before)

    def test_invalid_or_conflicting_votes_never_report_a_clear_screen(self):
        scan = ballot(9, vetoes=[], yes=12)
        for vote in scan["votes"]:
            vote["vote"] = "YES"
        self.assertTrue(market_screen(scan)["met"])
        votes = scan["votes"]
        for change in ({"votes": votes[:-1]}, {"votes": votes[1:]+votes[1:2]},
                       {"votes": [*votes[:-1], None]}, {"source": "mock"},
                       {"faults": ["timeout"]}, {"faults": None}, {"vetoes": ["RUG_GUARD"]},
                       {"yes": 7}, {"yes": True}, {"votes": [*votes[:-1], {**votes[-1], "confidence": 120}]}):
            with self.subTest(fields=list(change)):
                self.assertFalse(market_screen(scan | change)["met"])

    def test_neither_partial_nor_ambiguous_execution_state_can_be_active(self):
        self.assertTrue(stops_active(ACCOUNT, NOW))
        for change in ({"authorized": False}, {"armed": True}, {"funded": False},
                       {"connected": False}, {"pending": True}, {"as_of": NOW+6},
                       {"halt_policy": "freeze_all"}, {"halt_until": 0}, {"halt_until": "yes"},
                       {"protective_stops_active": 1}, {"as_of": NOW-31}):
            with self.subTest(change=change):
                self.assertFalse(stops_active(ACCOUNT | change, NOW))

    def test_stale_or_inconsistent_accounts_cannot_enable_an_entry_badge(self):
        active = ACCOUNT | dict(budget=10, capital=10, equity=8.50, halt_until=0,
                                protective_stops_active=False, armed=True)
        self.assertTrue(entry_session(active, NOW))
        for change in ({"authorized": False}, {"wallet": ""}, {"funded": False},
                       {"connected": False}, {"pending": True}, {"as_of": NOW+6},
                       {"equity": 8.49}, {"halt_until": NOW+10}, {"stale": ["asset"]},
                       {"budget": 500}, {"capital": 500}, {"as_of": NOW-31}):
            with self.subTest(change=change):
                self.assertFalse(entry_session(active | change, NOW))


@patch("time.time", return_value=NOW)
class GuardianLinkTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        write(self.path / "ui.json", dict(pid=300, port=8765))
        write(self.path / "supervisor.json", SUPERVISOR)
        write(self.path / "guardian.json", GUARDIAN)
        write(self.path / "status.json", monitored())

    def test_new_wallet_shows_profile_choices_instead_of_a_fixed_floor(self, _):
        status = monitored()
        status["portfolio"] = dict(wallet="", armed=False, authorized=False, connected=False,
                                   execution="real", budget=10, risk_mode="fixed", halt_until=0)
        for out in (report_html(status, SUPERVISOR, GUARDIAN),
                    view(dict(status, supervisor=SUPERVISOR, guardian=GUARDIAN), width=130, height=44)):
            self.assertIn("Net balance or fixed", out)
            self.assertIn("10% max", out)
            self.assertNotIn("24h halt below", out)
            self.assertNotIn("AUTOMATIC SWAPS", out)

    def test_net_balance_ranges_caps_watch_only_and_stale_authorization(self, _):
        status = balance_snapshot()
        account = status["portfolio"]
        write(self.path / "status.json", status)
        data = snapshot(self.path)["status"]
        public = data["portfolio"]
        self.assertEqual(data["limits"], dict(budget=10, floor=0, min_entry=.32, max_entry=.62))
        self.assertEqual(public["risk_mode"], BALANCE)
        self.assertEqual(public["entry_cap"], .58)
        self.assertNotIn("capital_exact", public)
        self.assertTrue(entry_session(account, NOW))
        self.assertFalse(stops_active(account, NOW))

        def views():
            return (report_html(status, SUPERVISOR, GUARDIAN),
                    view(dict(status, supervisor=SUPERVISOR, guardian=GUARDIAN), width=130, height=44))

        for out in views():
            for needle in ("NO PAUSE", "Entire wallet at risk", "$0.32–$0.62", "$0.58",
                           "10% max", "AUTOMATIC SWAPS", "$10.00"):
                self.assertIn(needle, out)
            for needle in ("$8.50", "24h halt", "Trading halted", "HALT ·", "PROTECTIVE STOPS ONLY"):
                self.assertNotIn(needle, out)
        compact = view(dict(status, supervisor=SUPERVISOR, guardian=GUARDIAN), width=80, height=24)
        self.assertIn("NO PAUSE", compact)
        self.assertLessEqual(len(compact.splitlines()), 24)
        account.update(authorized=False, armed=False)
        for out in views():
            self.assertIn("WATCH ONLY", out)
            self.assertIn("NO PAUSE", out)
            self.assertNotIn("AUTOMATIC SWAPS", out)
        account.update(authorized=True, armed=True, as_of=NOW - 31, message="Session enabled")
        self.assertFalse(entry_session(account, NOW))
        for out in views():
            self.assertIn("SESSION UNVERIFIED", out)
            self.assertNotIn("Session enabled", out)
            self.assertNotIn("AUTOMATIC SWAPS", out)
        account.update(as_of=NOW, equity=9.3)
        write(self.path / "status.json", status)
        self.assertEqual(snapshot(self.path)["status"]["portfolio"]["entry_cap"], .62)
        status["at"] = NOW - 180
        for out in views():
            self.assertIn("SESSION UNVERIFIED", out)
            self.assertNotIn("AUTOMATIC SWAPS", out)
        status["at"] = NOW
        account.update(equity=2.91)
        self.assertFalse(entry_session(account, NOW))
        for out in views():
            self.assertIn("Below", out)
            self.assertNotIn("Trading halted", out)
            self.assertNotIn("AUTOMATIC SWAPS", out)

    def test_conflicting_profiles_do_not_fall_back_to_fixed(self, _):
        for change in (dict(risk_mode="unrecognized"), dict(risk_mode=FIXED),
                       dict(risk_mode=FIXED, halt_policy="freeze_all"),
                       dict(capital_exact="6.219"), dict(capital_exact=None),
                       dict(armed=True, funded=False), dict(halt_policy="protective_stops"),
                       dict(halt_until=NOW + 86400), dict(protective_stops_active=True)):
            with self.subTest(change=change):
                status = balance_snapshot()
                p = status["portfolio"]
                p.update(change)
                self.assertFalse(entry_session(p, NOW))
                self.assertFalse(stops_active(p, NOW))
                write(self.path / "status.json", status)
                data = snapshot(self.path)["status"]
                self.assertEqual(data["limits"], {})
                self.assertEqual(data["scans"], [])
                self.assertTrue(data["portfolio"]["risk_unverified"])
                self.assertIsNone(data["portfolio"]["armed"])
                self.assertNotIn("entry_cap", data["portfolio"])
                self.assertEqual(read(self.path / "status.json"), status)
                for out in (report_html(status, SUPERVISOR, GUARDIAN),
                            view(dict(status, supervisor=SUPERVISOR, guardian=GUARDIAN), 130, 44)):
                    self.assertIn("RISK PROFILE UNVERIFIED", out)
                    self.assertNotIn("AUTOMATIC SWAPS", out)
                    self.assertNotIn("NO PAUSE", out)
                    self.assertNotIn("$8.50", out)

    def test_budget_profile_and_prior_snapshot_quarantine(self, _):
        status = monitored()
        status["portfolio"].update(budget=10, capital=10, equity=10.20, halt_until=0,
                                   protective_stops_active=False, armed=True)

        def views():
            return (report_html(status, SUPERVISOR, GUARDIAN),
                    view(dict(status, supervisor=SUPERVISOR, guardian=GUARDIAN), width=130, height=44))

        write(self.path / "status.json", status)
        state = snapshot(self.path)["status"]
        self.assertEqual(state["limits"], dict(budget=10, floor=8.50, min_entry=.50, max_entry=1))
        self.assertFalse(state["portfolio"].get("prior_budget"))
        for out in views():
            for needle in ("$10.00", "$0.50–$1.00", "$8.50", "10% max", "AUTOMATIC SWAPS", "$10.20"):
                self.assertIn(needle, out)
            for old in ("$500", "$425", "PRIOR BUDGET"):
                self.assertNotIn(old, out)

        for key in ("budget", "capital"):
            with self.subTest(key=key):
                status["portfolio"].update(budget=10, capital=10, message="Prior $500 spending limit")
                status["portfolio"][key] = 500
                write(self.path / "status.json", status)
                state = snapshot(self.path)["status"]
                self.assertTrue(state["portfolio"]["prior_budget"])
                self.assertEqual(state["portfolio"]["budget"], 10)
                self.assertNotIn("Prior $500", json.dumps(state))
                self.assertEqual(state["scans"], [])
                self.assertEqual(read(self.path / "status.json"), status)
                for out in views():
                    self.assertIn("PRIOR BUDGET", out)
                    self.assertNotIn("AUTOMATIC SWAPS", out)
                    self.assertNotIn("Prior $500", out)

    def test_only_fresh_matching_guardian_can_advertise_its_dashboard(self, _):
        self.assertEqual(dashboard_url(self.path), "http://127.0.0.1:8765/")
        self.assertTrue(snapshot(self.path)["guardian"]["linked"])
        for change in ({"state": "restarting"}, {"at": NOW-30.01}, {"at": NOW+5.01},
                       {"pid": 300.0}, {"pid": 301}, {"supervisor_pid": 401},
                       {"supervisor_pid": True}, {"guardian_id": "old"}, {"guardian_id": None}):
            with self.subTest(change=change):
                write(self.path / "guardian.json", GUARDIAN | change)
                self.assertIsNone(dashboard_url(self.path))
                self.assertFalse(snapshot(self.path)["guardian"]["linked"])
        write(self.path / "guardian.json", GUARDIAN)
        for change in ({"state": "stopped"}, {"at": NOW-31}, {"guardian_pid": 301},
                       {"guardian_pid": True}, {"guardian_id": "old"}, {"guardian_id": ""}):
            with self.subTest(change=change):
                write(self.path / "supervisor.json", SUPERVISOR | change)
                self.assertIsNone(dashboard_url(self.path))
        write(self.path / "supervisor.json", SUPERVISOR)
        write(self.path / "ui.json", dict(pid=400, port=8765))
        self.assertIsNone(dashboard_url(self.path))

    def test_generation_and_scanner_ownership(self, _):
        self.assertTrue(guardian_matches(SUPERVISOR, GUARDIAN, NOW))
        self.assertTrue(linked(monitored(), SUPERVISOR, GUARDIAN, NOW))
        for change in ({"run_id": "old"}, {"pid": 501}, {"pid": None}):
            self.assertFalse(linked(monitored() | change, SUPERVISOR, GUARDIAN, NOW))
        self.assertFalse(linked(monitored(), SUPERVISOR, GUARDIAN | {"guardian_id": "old"}, NOW))
        self.assertFalse(linked(monitored(), SUPERVISOR | {"at": NOW-31}, GUARDIAN, NOW))

    def test_health_projection_hides_full_address_debug_data_and_chain_signatures(self, _):
        status = monitored()
        scan = status["scans"][0]
        scan["votes"][0]["extra"] = "private field"
        status["sources"].update(secret="private field")
        status.update(private="private field")
        status["workers"]["X_SENTIMENT"]["debug"] = "private field"
        status["portfolio"].update(secret="private field",
            history=[{"signature": "private field", "action": "BUY", "owner": "private field"}],
            positions=[{"symbol": "TEST", "wallet": "private field"}])
        write(self.path / "status.json", status)
        write(self.path / "guardian.json", GUARDIAN | {"private": "private field"})
        write(self.path / "supervisor.json", SUPERVISOR | {"private": "private field"})
        write(self.path / "decisions.jsonl", scan)
        data = snapshot(self.path)
        self.assertNotIn("private field", json.dumps(data))
        self.assertNotIn(ACCOUNT["wallet"], json.dumps(data))
        self.assertEqual(data["status"]["portfolio"]["wallet"], "WWWWWW…WWWWW")
        self.assertIn("fill_id", data["status"]["portfolio"]["history"][0])
        self.assertEqual(data["status"]["sources"]["Solana mint"], "1/1 fetched")
        self.assertEqual(data["status"]["scans"][0]["mint_check"], "Unchecked extensions")
        self.assertFalse(data["status"]["scans"][0]["market_screen"]["met"])
        rows = recent(self.path)
        self.assertNotIn("private field", json.dumps(rows))
        self.assertEqual(rows[0]["market_screen"], data["status"]["scans"][0]["market_screen"])
        self.assertEqual(read(self.path / "status.json"), status)

    def test_both_presentations_distinguish_active_protection_and_full_freeze(self, _):
        status = monitored()
        def presentations():
            return (report_html(status, SUPERVISOR, GUARDIAN),
                    view(dict(status, supervisor=SUPERVISOR, guardian=GUARDIAN), width=150, height=48))
        page, terminal = presentations()
        for out in (page, terminal):
            self.assertIn("PROTECTIVE STOPS ONLY", out)
            self.assertIn("8/9", out)
            self.assertIn("Guardian", out)
            self.assertIn("Token-2022", out)
            self.assertNotIn(ACCOUNT["wallet"], out)
        self.assertIn("12/12 responsive", page)
        self.assertIn("Workers 12/12", terminal)
        status["portfolio"]["halt_policy"] = "freeze_all"
        page, terminal = presentations()
        self.assertIn("freezes entries and exits", page)
        self.assertIn("HALT · all swaps", terminal)
        self.assertNotIn("PROTECTIVE STOPS ONLY", page+terminal)
        status["workers"]["X_SENTIMENT"]["pid"] = status["workers"]["RUG_GUARD"]["pid"]
        page, terminal = presentations()
        self.assertIn("10/12 responsive", page)
        self.assertIn("Workers 10/12", terminal)
        status["run_id"] = "previous"
        page, terminal = presentations()
        self.assertIn("0/12 responsive", page)
        self.assertIn("Workers 0/12", terminal)

    def test_debit_does_not_inflate_equity_or_depress_performance(self, _):
        status = monitored()
        portfolio = status["portfolio"]
        portfolio.update(halt_until=0, protective_stops_active=False, cash=8.70, capital=10, equity=9.50,
                         external_debits_usd=.50, trading_pnl=0, realized=0, unrealized=0,
                         last_external_debit={"at": NOW - 120, "usd": .50, "usdc_raw": 500_000,
                                              "lamports": 0, "recipient": "private field"},
                         equity_curve=[dict(at=NOW - 300, equity=10, trading_pnl=0,
                                            external_debits_usd=0),
                                       dict(at=NOW - 120, equity=9.50, trading_pnl=0,
                                            external_debits_usd=.50)])
        write(self.path / "status.json", status)
        public = snapshot(self.path)["status"]["portfolio"]
        self.assertEqual(public["equity_curve"], portfolio["equity_curve"])
        self.assertNotIn("private field", json.dumps(public))
        self.assertEqual(public["trading_pnl"], 0)
        self.assertEqual(public["equity"], 9.50)
        terminal = view(dict(status, supervisor=SUPERVISOR, guardian=GUARDIAN), width=130, height=42)
        page = report_html(status, SUPERVISOR, GUARDIAN)
        for out in (page, terminal):
            for item in ("External debits $0.50", "$9.50", "$0.00"):
                self.assertIn(item, out)
            self.assertNotIn("-$0.50", out)
            self.assertNotIn("−$0.50", out)
        self.assertIn("Trading PnL $0.00", terminal)
        compact = view(dict(status, supervisor=SUPERVISOR, guardian=GUARDIAN), width=80, height=24)
        self.assertIn("Trading PnL $0.00", compact)
        self.assertIn("External debits $0.50", compact)
        self.assertLessEqual(len(compact.splitlines()), 24)
        self.assertIn("Net PnL", page)
        self.assertIn("Latest debit $0.50", page)
        self.assertIn("low $9.50, high $10.00", page)

    @unittest.skipUnless(shutil.which("node"), "Node is optional for the web presentation tests")
    def test_live_web_state_uses_heartbeats_real_votes_and_fresh_authorization(self, _):
        """Exercise the shipped JS against a local data fixture. No network or browser."""
        data = snapshot(self.path)
        data["status"]["sources"]["GMGN"] = '<img src="bad"> key not configured'
        write(self.path / "status.json", balance_snapshot())
        data["net"] = snapshot(self.path)["status"]
        page = (WEB / "index.html").read_text(encoding="utf-8")
        script = (WEB / "app.js").read_text(encoding="utf-8")
        calculations = script.split("document.addEventListener('click'")[0]
        self.assertNotEqual(calculations, script)
        fixture = """
const assert = require('node:assert/strict');
const elements = new Map();
function element(id){
  return {id, dataset:{}, classList:{toggle(){}}, innerHTML:'', textContent:'',
    children:[],appendChild(x){this.children.push(x);elements.set(x.id,x)},
    close(){this.open=false},showModal(){this.open=true}};
}
for(const match of PAGE.matchAll(/\\bid="([^"]+)"/g))elements.set(match[1],element(match[1]));
const document={
  querySelectorAll(){return []},
  querySelector(){return element('indicator')},
  createElement(){return element('temp')},
  getElementById(id){const node=elements.get(id);if(!node&&!id.startsWith('agent-'))throw Error(id);return node}
};
const window = {scrollTo(){}};
Date.now=()=>1800000000000;
"""
        check = """
assert.equal(walletMode(),'Checking');
supervisor=fixture.supervisor;guardian=fixture.guardian;statusData=fixture.status;
hasConnection=true;historyRows=scans();
assert.equal(currentPulse(1799999990),true);
assert.equal(currentPulse(1799999989.99),false);
assert.equal(currentPulse(1800000000.01),false);
assert.equal(assetBreakdown({wallet:'fixture',equity:6.75,lamports:20000000,cash:5.54321,positions:[]}),
  '5.54321 USDC  +  0.020 SOL');
assert.equal(assetBreakdown({wallet:'fixture',equity:6.75,cash:5.54321,positions:[]}), '');
switchView('checks');updateHealth();
assert.equal($('guardianStatus').textContent,'Monitoring');
assert.equal($('processStatus').textContent,'12/12 online');
assert.match($('processInfo').textContent,/12\\/12 current/);
assert.equal($('sessionStatus').textContent,'Stops only');
assert.match($('haltStatus').textContent,/trailing stops/);
assert.match($('evidenceChecks').innerHTML,/&lt;img/);
assert.doesNotMatch($('evidenceChecks').innerHTML,/<img/);
assert.match($('marketChecks').innerHTML,/8\\/9 yes/);
assert.match($('marketChecks').innerHTML,/Veto/);
assert.match($('checkTotal').textContent,/0 of the last 1/);
voteDetails(scans()[0]);
assert.match($('modalBody').innerHTML,/Unchecked extensions/);
assert.match($('modalBody').innerHTML,/Token-2022/);
assert.match($('modalBody').innerHTML,/Incomplete/);
assert.deepEqual(Object.entries(labels),Object.entries(statusData.role_labels));
const liveReview=scans()[0],unchanged=JSON.stringify(liveReview.votes);
Object.assign(liveReview,{at:1799999997,x_coverage:false,x_status:'export missing',
  tg_coverage:false,tg_status:'off',dev_coverage:false,dev_status:'no verified earlier launch',
  quote_coverage:false,quote_status:'exit quote timed out',volume_coverage:true,
  volume_status:'full windows',migration_coverage:true,migration_status:'completed curve',
  x_link:'https://x.com/Example_Read',tg_link:'https://t.me/ExampleFeed',
  tg_members:12500,tg_public_status:'public channel listed',market_context:'Market <signal>'});
const summaryBefore=sourceSummary();
assert.equal(summaryBefore.count,2);
assert.equal(summaryBefore.label,'2 of 6 checks');
assert.equal(evidenceState(false,'Creator risk flag · sale observed on this launch'),'Risk flag');
assert.equal(evidenceState(true,'Adverse creator history or sale observed'),'Risk flag');
assert.equal(evidenceState(false,'review limit reached at 32 signatures, earlier history unknown'),'History limit');
assert.equal(evidenceState(false,'creator signature check pending'),'In progress');
assert.equal(sourceReview(inputs[2],[liveReview,{dev_coverage:false,dev_status:'Creator risk flag'}]).state,'Risk flag');
assert.equal(evidenceState(false,'search skipped · no verified two-way quote'),'Skipped');
Object.assign(statusData.sources||={},{'X connection':'Weir verified','Channel sizes':'Bot verified · public channel sizes only',
       'X allowance':'2 free credits used or reserved today · 50 per UTC day'});
assert.deepEqual(summaryBefore.items.map(i=>i.state),['Unconfigured','Inactive','Missing evidence','Complete','Complete','Unavailable']);
assert.equal(sourceReview(inputs[0],[liveReview,{x_coverage:true}]).state,'Partial');
updateHealth();
for(const key of ['X','Telegram','Creator','Migration','Volume','Entry/exit','Unconfigured','Inactive','Missing evidence'])
  assert.ok($('evidenceChecks').innerHTML.includes(key),key);
for(const key of ['Weir verified','Bot verified','2 free credits','50 per UTC day'])
  assert.ok($('evidenceChecks').innerHTML.includes(key),key);
assert.match($('coverageCaption').textContent,/Six checks per token/);
assert.match($('evidenceChecks').innerHTML,/voters reporting/);
assert.match($('evidenceChecks').innerHTML,/token reviewed/);
const cooling=[{x_coverage:false,x_status:'Weir free sample cooling down'},
  {x_coverage:false,x_status:'Search skipped · outside this scan’s free sample'},
  {x_coverage:false,x_status:'search skipped · no verified two-way quote'}];
const sampleStatus=sourceReview(inputs[0],cooling);
assert.equal(sampleStatus.state,'On hold');assert.equal(sampleStatus.count,0);
assert.match(evidenceHint(sampleStatus,cooling),/Free search paused/);
assert.equal(sourceReview(inputs[0],cooling.slice(1)).state,'Skipped');
assert.equal(sourceReview(inputs[0],[...cooling,{x_coverage:true}]).state,'Partial');
const sizes=[{tg_members:14,tg_coverage:false,tg_status:'Channel sizes only · no post sample'}];
assert.match(evidenceHint(sourceReview(inputs[1],sizes),sizes),/1 public count, no posts/);
const checks=connectionRows({'X connection':'Weir verified · 1,998 free credits at last check · narrower read:x key recommended',
  'X allowance':'2 free credits used or reserved today · 50 per UTC day · searches paused until at least 23 Dec 21:47 UTC'});
assert.ok(checks.some(row=>row[0]==='Next search'&&row[1].includes('21:47 UTC')));
assert.ok(checks.some(row=>row[0]==='Key permissions'&&row[1].includes('Broader')));
assert.ok(checks.some(row=>row[0]==='Weir balance'&&row[1].includes('1,998')));
assert.deepEqual(connectionRows({'X allowance':'Automatic X searches off'}),[['X allowance','Automatic X searches off']]);
openSource('tg');assert.match($('modalBody').innerHTML,/authorized local export/);
assert.match($('modalBody').innerHTML,/Connect Social[.]cmd/);
voteDetails(liveReview);
assert.match($('modalBody').innerHTML,/12,500/);
assert.match($('modalBody').innerHTML,/public channel listed/);
assert.match($('modalBody').innerHTML,/Market &lt;signal&gt;/);
assert.match($('modalBody').innerHTML,/Public context adds no votes/);
assert.match($('modalBody').innerHTML,/Discovery only/);
assert.match($('modalBody').innerHTML,/noopener noreferrer/);
assert.equal(($('modalBody').innerHTML.match(/target="_blank"/g)||[]).length,2);
assert.ok(discoveryLinks({x_link:'https://x.com/i/communities/123'}));
assert.ok(discoveryLinks({x_link:'https://x.com/Example/status/456'}));
for(const bad of ['https://x.com@other.invalid/foo','https://x.com/intent','https://x.com/foo?url=evil',
                  'https://t.me/+abc','https://t.me/private/4','http://x.com/foo','javascript:void(0)','https://x.com/a"'])
  assert.equal(discoveryLinks({x_link:bad,tg_link:bad}),'');
assert.equal(JSON.stringify(liveReview.votes),unchanged);
const old={...liveReview,legacy_roles:true,votes:[{agent:'SCOUT',vote:'YES',confidence:70,reason:'Earlier check'},
  {agent:'SOCIAL_SENTIMENT',vote:'NO',confidence:0,reason:'No sample'}]};
voteDetails(old);
assert.match($('modalBody').innerHTML,/Earlier role set/);assert.match($('modalBody').innerHTML,/Scout/);
assert.match($('modalBody').innerHTML,/Social sentiment/);assert.doesNotMatch($('modalBody').innerHTML,/TG Scanner/);
historyRows=[liveReview,old];updateHealth();assert.match($('checkTotal').textContent,/0 of the last 1/);
historyRows=[liveReview];
for(const [name,w] of Object.entries(statusData.workers)){
  w.last_mint=liveReview.mint;w.last_symbol=liveReview.symbol;
  w.last_vote=liveReview.votes.find(v=>v.agent===name).vote;
}
switchView('workers');updateHealth();
for(const [i,group] of ['research','scanning','execution'].entries()){
  const cards=$('team-'+group).children;
  assert.equal(cards.length,4);assert.equal($('count-'+group).textContent,'4/4 online');
  assert.deepEqual(cards.map(el=>el.dataset.worker),Object.keys(statusData.role_labels).slice(i*4,i*4+4));
  for(const el of cards)assert.ok(el.innerHTML.includes(statusData.role_labels[el.dataset.worker]));
}
assert.match($('agent-RUG_GUARD').innerHTML,/Vetoed this candidate/);
assert.match($('agent-X_SENTIMENT').innerHTML,/Unconfigured/);
assert.match($('teamMode').textContent,/Stops only/);
assert.match($('teamFunds').textContent,/Funded/);
assert.match($('teamVeto').textContent,/1 vetoed/);
openWorker('MIGRATION');assert.equal($('modalTitle').textContent,'Migration');
assert.match($('modalBody').innerHTML,/matching active pool/);
switchView('checks');
openPanel('sources');
assert.match($('modalBody').innerHTML,/Connect GMGN/);
assert.match($('modalBody').innerHTML,/\\$100 held at GMGN/);
assert.match($('modalBody').innerHTML,/separate from the trading wallet/);
openPanel('risk');
assert.match($('modalBody').innerHTML,/Protective stops only/);
for(const part of ['$10.00','$0.50–$1.00','10% of equity','$8.50','rent'])
  assert.ok($('modalBody').innerHTML.includes(part),part);
openWallet();assert.match($('modalBody').innerHTML,/Verify Recovery/);
assert.doesNotMatch($('modalBody').innerHTML,/WWWWWWWWWWW/);
for(const part of ['0.01 SOL','native USDC','USDT','href="/funding"','Check Binance fees against $10'])
  assert.ok($('modalBody').innerHTML.includes(part),part);
for(const part of ['Start Swaps.cmd','NO PAUSE','new wallet','never starts trading','fixed startup minimum does not apply'])
  assert.ok($('modalBody').innerHTML.includes(part),part);
hasConnection=false;openWallet();
assert.match($('modalBody').innerHTML,/Local calculator offline/);
assert.doesNotMatch($('modalBody').innerHTML,/href=/);
hasConnection=true;
book().pending=true;updateHealth();
assert.equal(walletMode(),'Paused');assert.equal(protective(),false);
book().pending=false;book().halt_policy='freeze_all';updateHealth();
assert.match($('haltStatus').textContent,/all buys and sells/);
assert.match($('notice').textContent,/including exits/);
book().halt_until=0;book().equity=8.50;book().armed=true;updateHealth();
assert.equal(armed(),false);
Object.assign(book(),{protective_stops_active:false,stale:[],positions:[]});updateHealth();
assert.equal(armed(),true);
book().positions=[{stale:true}];assert.equal(armed(),false);
book().positions=[];
assert.equal(signedPnl(-.0012),'−$0.0012');
assert.equal(signedPnl(.00004),'+under $0.0001');
const waitingInterval={due:0,matched:0,higher:0,median_move_pct:null};
statusData.followups={tokens:3,approvals:0,median_gap_pct:2.25,
  five:{due:2,matched:1,higher:0,median_move_pct:-2.5},fifteen:waitingInterval};
laterQuotes(true);
assert.equal($('laterStats').hidden,false);
assert.equal($('laterFive').textContent,'-2.50% median');
assert.match($('laterFiveCount').textContent,/1 unknown/);
assert.equal($('laterFifteen').textContent,'Waiting');
assert.equal($('laterGap').textContent,'+2.25%');
statusData.followups.five.matched=3;laterQuotes(false);
assert.equal($('laterStats').hidden,true);
delete statusData.followups;
book().equity=8.49;updateHealth();
assert.equal(armed(),false);assert.equal(walletMode(),'Verify halt');
assert.match($('notice').textContent,/Verify the drawdown halt/);
book().equity=8.50;
book().budget=500;updateHealth();
assert.equal(armed(),false);assert.equal(walletMode(),'Verify budget');
assert.equal(scans().length,0);
assert.match($('marketChecks').innerHTML,/No recent market votes/);
book().budget=10;updateHealth();
assert.equal(armed(),true);
book().as_of-=25;updateHealth();
assert.equal(armed(),false);
assert.match($('capitalLabel').textContent,/Last known/);
statusData.workers.X_SENTIMENT.last_pid=100;updateHealth();
assert.match($('processInfo').textContent,/11\\/12 current/);
statusData.workers.X_SENTIMENT.pid=statusData.workers.WHALE_TRACKER.pid;updateHealth();
assert.equal($('processStatus').textContent,'10/12 online');
switchView('workers');
assert.match($('workerCaption').textContent,/10 of 12 online/);
assert.match($('agent-X_SENTIMENT').innerHTML,/unverified/);
assert.equal($('count-research').textContent,'2/4 online');
assert.equal($('team-research').children.length,4);
guardian.at-=35;updateHealth();
assert.equal(connected(),false);
assert.equal($('agents').textContent,'0/12 online');
assert.equal($('mode').textContent,'Verify wallet');
switchView('checks');
assert.equal($('guardianStatus').textContent,'Unverified');
assert.match($('notice').textContent,/unverified/);
openPanel('system');assert.match($('modalBody').innerHTML,/Unverified/);
guardian.at=1800000000;book().as_of=1800000000;
Object.assign(book(),{capital:10,equity:9.50,external_debits_usd:.50,realized:0,unrealized:0,
  last_external_debit:{at:1799999930,usd:.50,usdc_raw:500000,lamports:0},
  equity_curve:[{at:1799999860,equity:10,trading_pnl:0},{at:1799999930,equity:9.50,trading_pnl:0}]});
assert.equal(tradingResult(),0);
book().trading_pnl=0;
assert.match(summary(),/\\$9\\.50/);
assert.match(summary(),/Trading P&amp;L \\$0\\.00/);
assert.match(summary(),/External debits of \\$0\\.50/);
openPanel('portfolio');
assert.match($('modalBody').innerHTML,/External debits/);
assert.match($('modalBody').innerHTML,/Last debit/);
assert.match($('modalBody').innerHTML,/\\$9\\.50/);
assert.doesNotMatch($('modalBody').innerHTML,/−\\$0\\.50/);
currentMarket='equity';$('chart').clientWidth=320;$('chart').clientHeight=95;
conversationStarted=true;lastCycle=statusData.run_id+':'+statusData.cycle;
refreshAccount();
assert.equal($('balance').textContent,'$9.50');
assert.match($('pnl').innerHTML,/Trading P&amp;L \\$0\\.00/);
assert.match($('pnl').innerHTML,/0\\.00%/);
assert.doesNotMatch($('pnl').innerHTML,/-5|−5/);
assert.equal($('chartPrice').textContent,'$9.50');
assert.equal($('chartChange').textContent,'Trading P&L $0.00');
assert.equal($('chartSource').textContent,'External debits $0.50');
assert.equal($('chartChange').textContent.includes('-5'),false);
assert.equal($('chart').innerHTML.includes('NaN'),false);
assert.equal(book().equity,9.50);
const beforeMarks=JSON.parse(JSON.stringify(book()));
Object.assign(book(),{wallet:'test',funded:true,pending:false,realized:0,trading_pnl:-.0066,unrealized:-.0066,
    external_debits_usd:0,positions:[],history:[],equity:9.9934,equity_curve:[{at:1799999930,equity:9.9934,trading_pnl:-.0066}]});
refreshAccount();
assert.equal(holdingsOnly(),true);
assert.match($('pnl').innerHTML,/Wallet change/);
assert.match($('pnl').innerHTML,/No swaps recorded · SOL and USDC value only/);
assert.match($('chartChange').textContent,/Wallet change/);
assert.match(summary(),/No swaps recorded/);
openPanel('portfolio');
assert.match($('modalBody').innerHTML,/SOL and USDC prices/);
for(const change of [{history:[{action:'BUY'}]},{pending:true},{positions:[{}]},{funded:false},
    {external_debits_usd:.1},{realized:-1},{history:null},{pending:undefined}]){
  assert.equal(holdingsOnly({...book(),...change}),false);
}
Object.assign(book(),beforeMarks);
refreshAccount();
assert.doesNotMatch($('pnl').innerHTML,/No swaps recorded/);
window.location={hash:'#agents'};viewFromAnchor();assert.equal(currentView,'workers');
window.location.hash='#checks';viewFromAnchor();assert.equal(currentView,'checks');
window.location.hash='#authorize';viewFromAnchor();assert.equal(currentView,'checks');
delete window.location;
Object.assign(book(),{wallet:'',equity:null,capital:null,cash:null,connected:false,authorized:false,funded:false,
                      armed:false,external_debits_usd:0,history:[],equity_curve:[]});
refreshAccount();
assert.equal($('balance').textContent,'$10.00');
assert.match($('pnl').innerHTML,/No balance reported/);
assert.match($('capitalLabel').textContent,/Budget limit/);
assert.equal($('cash').textContent,'—');assert.equal($('positions').textContent,'—');
assert.match(summary(),/No funds have been verified/);
updateHealth();assert.equal(walletMode(),'Watch only');
assert.equal($('entrySize').textContent,'10% max');
assert.match($('profileLabel').textContent,/Net balance or fixed/);
assert.doesNotMatch($('profileLabel').textContent,/8[.]50/);
delete book().funded;updateHealth();
assert.equal(awaitingProfile(),true);
openPanel('risk');
for(const bit of ['Net balance','Fixed limits','No account pause','5–10% of first net value','10% of current equity'])
  assert.ok($('modalBody').innerHTML.includes(bit),bit);
assert.ok(!$('modalBody').innerHTML.includes('Freeze all swaps'));
statusData=fixture.net;switchView('checks');updateHealth();
assert.equal(armed(),true);assert.equal(walletMode(),'Automatic swaps');
assert.equal($('entrySize').textContent,'$0.32–$0.58');
assert.match($('profileLabel').textContent,/NO PAUSE/);
assert.match($('notice').textContent,/entire wallet can be lost/);
assert.match($('haltStatus').textContent,/15% hard stop/);
assert.equal(belowFloor(),false);assert.equal(stoppedForLoss(),false);
openPanel('risk');
for(const part of ['NO PAUSE','$0.32–$0.62','$0.58','10 of 12','−15%','10% of equity','entire wallet can be lost'])
  assert.ok($('modalBody').innerHTML.includes(part),part);
assert.ok(!$('modalBody').innerHTML.includes('$8.50'));
openWallet();
assert.ok(!$('modalBody').innerHTML.includes('$8.50'));
assert.match($('modalBody').innerHTML,/NO PAUSE/);
assert.match($('modalBody').innerHTML,/complete confirmation line/);
assert.doesNotMatch($('modalBody').innerHTML,/ARM NO PAUSE/);
// Same scan throughout. Voter heartbeats cannot by themselves change wallet access.
const chat=$('messages').children;
const lastChat=()=>chat.at(-1).innerHTML;
ask('ARM synthetic-input');
assert.match(lastChat(),/cannot authorize swaps/);
assert.ok(!chat.some(node=>node.innerHTML.includes('synthetic-input')));
supervisor.online=12;Object.assign(statusData.sources,{BTC:'Kraken',SOL:'Coinbase'});
Object.assign(book(),{cash:0,cash_usd:0,message:'Automatic swaps enabled. Monitoring positions and votes.'});
refreshAccount();updateHealth();
assert.equal($('cash').textContent,'0.00');
assert.equal($('entryStatus').textContent,'Entries waiting');
assert.match(walletBlocker(),/balance is zero/);
assert.doesNotMatch($('notice').textContent,/Automatic swaps enabled/);
book().cash=3;book().cash_usd=3;updateHealth();
assert.equal($('entryStatus').textContent,'Ready for review');
assert.equal($('mode').textContent,'Automatic swaps');
assert.match($('modalBody').innerHTML,/Ready for review/);
const before=chat.length;
book().armed=false;book().stale=['test'];updateHealth();
assert.equal($('mode').textContent,'Auto · waiting');
assert.equal(chat.length,before+1);
assert.match(lastChat(),/Auto · waiting/);
assert.doesNotMatch($('modalBody').innerHTML+$('notice').textContent,/Automatic swaps enabled/);
book().authorized=false;book().stale=[];updateHealth();
assert.equal($('processStatus').textContent,'12/12 online');
assert.equal($('sessionStatus').textContent,'Watch only');
assert.equal($('entryStatus').textContent,'Swaps off');
assert.match(lastChat(),/Automatic swaps are off/);
assert.doesNotMatch($('modalBody').innerHTML+$('notice').textContent,/Automatic swaps (enabled|authorized)/);
updateHealth();refreshAccount();updateHealth();
assert.equal(chat.length,before+2);
book().authorized=true;book().armed=true;updateHealth();
assert.match(lastChat(),/The wallet is authorized/);
assert.equal(chat.length,before+3);
supervisor.online=11;updateHealth();
assert.equal($('entryStatus').textContent,'Entries waiting');
supervisor.online=12;
book().equity=2.91;book().entry_cap=.29;updateHealth();
assert.equal(armed(),false);assert.equal(walletMode(),'Auto · waiting');
assert.equal($('entrySize').textContent,'Below minimum');
assert.match(walletBlocker(),/below the minimum/);
assert.equal(stoppedForLoss(),false);
book().equity=5.876;book().entry_cap=.58;
book().authorized=false;book().armed=false;updateHealth();
assert.equal(walletMode(),'Watch only');assert.equal(armed(),false);
book().authorized=true;book().armed=true;book().as_of-=35;updateHealth();
assert.equal(armed(),false);assert.equal(walletMode(),'Verify wallet');
assert.match($('profileLabel').textContent,/Last known/);
assert.doesNotMatch($('notice').textContent,/Automatic swaps enabled/);
book().as_of=1800000000;statusData.at-=180;updateHealth();
assert.equal(walletMode(),'Verify wallet');assert.equal(armed(),false);
statusData.at+=180;book().halt_until=1800000090;updateHealth();
assert.equal(armed(),false);assert.equal(walletMode(),'Verify risk');
assert.equal($('entrySize').textContent,'—');
book().halt_until=0;statusData.limits.floor=8.50;updateHealth();
assert.equal(armed(),false);assert.equal(walletMode(),'Verify risk');
statusData.limits.floor=0;statusData.limits.max_entry=1;updateHealth();
assert.equal(armed(),false);assert.equal(walletMode(),'Verify risk');
statusData.limits.max_entry=.62;statusData.limits.min_entry=.32;book().risk_mode='unknown';updateHealth();
assert.equal(walletMode(),'Verify risk');assert.equal(scans().length,0);
"""
        program = ("const PAGE=" + json.dumps(page) + ";\nconst fixture=" + json.dumps(data)
                   + ";\n" + fixture + calculations + check)
        run = subprocess.run([shutil.which("node"), "-"], input=program, capture_output=True,
                             text=True, encoding="utf-8", timeout=10, cwd=self.path)
        self.assertEqual(run.returncode, 0, run.stderr)
