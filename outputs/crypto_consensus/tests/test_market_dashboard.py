"""Offline projections of fictional market ballots, including a change of strategy."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from agents.strength import MARKET, NAMES, ORIGINAL, REQUIRED
from core.models import AGENTS, ROLE_NAMES, VETOES
from dashboard.health import WALLET_CHECKS
from dashboard.report import report_html
from dashboard.server import WEB, _scan, _status, recent
from tests import test_server
from tests.test_dashboard import view
from tests.test_dashboard_readiness import NOW, SUPERVISOR, GUARDIAN, balance_snapshot
from tests.test_decision_review import DOM
from tests.test_observations import decision
from tests.test_quorum_ui import FIXTURE


def row(*no, **overrides):
    votes = [dict(agent=name, vote="NO" if name in no else "YES", confidence=85,
                  reason="Issuer warning on this token. Entry blocked."
                  if name == "DEV_WATCHER" and name in no else "Verified observation")
             for name in AGENTS]
    yes = len(AGENTS) - len(no)
    approved = yes >= 10 and not REQUIRED.intersection(no)
    return dict(source="live", event="approval" if approved else "skip",
                approved=approved, entered=False, faults=[], action="Scanned",
                roster=MARKET, market_at=NOW-8, market_hash="private-digest",
                at=NOW-4, cycle=14, symbol="TEST", mint="A"*43, yes=yes, votes=votes,
                vetoes=[name for name in AGENTS if name in VETOES and name in no],
                x_coverage=False, tg_coverage=False, dev_coverage=False, dev_status="off",
                x_link="https://x.com/Example", tg_members=1234, tg_status="off",
                migration_coverage=True, volume_coverage=True, quote_coverage=True) | overrides


def fixture(*scans):
    status = balance_snapshot()
    status.update(roster=MARKET, role_labels={"DEV_WATCHER": "Injected name"},
                  scans=list(scans))
    status["portfolio"].update(entry_strategy=MARKET, cash=5.1)
    status["sources"].update({"X selection": "old", "Telegram stream": "unavailable",
                              "Creator": "old", "Auxiliary": "0 X / 0 Telegram"})
    return status


class StrategyProjection(unittest.TestCase):
    def test_every_required_role_blocks_even_at_eleven(self):
        for name in AGENTS:
            with self.subTest(name=name):
                public = _scan(row(name))
                self.assertEqual(public["yes"], 11)
                self.assertIs(public["approved"], name not in REQUIRED)
                self.assertEqual(public["vote_path"]["required_no"], [name] if name in REQUIRED else [])
                self.assertIs(public["market_screen"]["met"], name not in REQUIRED - WALLET_CHECKS)
        self.assertTrue(_scan(row("TG_SCANNER", "X_SENTIMENT"))["approved"])
        self.assertFalse(_scan(row("TG_SCANNER", "X_SENTIMENT", "WHALE_TRACKER"))["approved"])

    def test_malformed_reviews_cannot_show_approvals(self):
        bad = row("DEV_WATCHER", approved=True)
        for sample in (bad, row(faults=["timeout"]), row(market_at=NOW), row(market_at=True),
                       row(market_at=None), row(yes=11), row(votes=row()["votes"][:-1]),
                       row(reference_only=True), row(entered=True), row(source="mock")):
            result = _scan(sample | {"vote_path": {"required_no": []}})
            self.assertNotIn("vote_path", result)
            self.assertFalse(result["approved"] or result["entered"] or result["market_screen"]["met"])

    def test_current_labels_history_and_projection_are_separate(self):
        market = row("DEV_WATCHER")
        old = row(roster=ORIGINAL, cycle=13)
        status = _status(fixture(market, old))
        self.assertEqual(status["roster"], MARKET)
        self.assertEqual(status["portfolio"]["entry_strategy"], MARKET)
        self.assertEqual(status["role_labels"], ROLE_NAMES | NAMES)
        self.assertEqual(tuple(status["role_labels"]), AGENTS)
        self.assertEqual(status["scans"], [_scan(market)])
        self.assertEqual(status["scans"][0]["market_at"], NOW-8)
        for text in ("private-digest", "market_hash", "Injected name", "Telegram", "X selection",
                     "dev_coverage", "x_coverage", "tg_coverage", "x_link", "tg_members", "missing_social"):
            self.assertNotIn(text, json.dumps(status))
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "decisions.jsonl").write_text(
                "\n".join(map(json.dumps, (old, market))), encoding="utf-8")
            a, b = recent(folder)
            self.assertEqual((a["roster"], b["roster"]), (MARKET, ORIGINAL))
            self.assertIn("required_no", a["vote_path"])
            self.assertIn("missing_social", b["vote_path"])
            self.assertNotIn("market_at", b)
            self.assertNotIn("private-digest", json.dumps([a, b]))

    @patch("dashboard.report.time.time", return_value=NOW)
    def test_offline_reports_and_terminal_use_the_same_names(self, _):
        status = fixture(row("DEV_WATCHER"))
        full = dict(status, supervisor=SUPERVISOR, guardian=GUARDIAN)
        for text in (report_html(status, SUPERVISOR, GUARDIAN), view(full, 145, 47)):
            for name in NAMES.values():
                self.assertIn(name, text)
            for old in ("X Sentiment", "TG Scanner", "Dev Check", "Telegram", "private-digest"):
                self.assertNotIn(old, text)
        mixed = report_html(fixture(row(), row(roster=ORIGINAL)), SUPERVISOR, GUARDIAN)
        original, strength = mixed.split('id="strength-matrix"')
        self.assertIn("X Sentiment", original)
        self.assertNotIn("X Sentiment", strength)
        self.assertIn("Price strength", strength)

    def test_mismatch_does_not_authorize_a_strategy(self):
        for change in (dict(authorized=False), dict(entry_strategy="private-digest"),
                       dict(entry_strategy=ORIGINAL), dict(funded=False)):
            s = fixture(row())
            s["portfolio"].update(change)
            public = _status(s)
            self.assertIsNone(public["portfolio"]["armed"])
            self.assertNotIn("private-digest", json.dumps(public))

    @patch("dashboard.observations.time.time", return_value=NOW)
    def test_benchmark_never_joins_or_caches_across_rosters(self, _):
        handler = test_server.ObservationHandlerTests()
        handler.setUp()
        self.addCleanup(handler.doCleanups)
        a = decision(NOW-500, market=9)
        b = dict(decision(NOW-300, market=9), roster=MARKET, market_at=NOW-300, approved=False)
        (handler.state / "decisions.jsonl").write_text(
            "\n".join(map(json.dumps, (a, b))), encoding="utf-8")
        for roster, first in ((ORIGINAL, NOW-500), (MARKET, NOW-300), (ORIGINAL, NOW-500)):
            (handler.state / "status.json").write_text(json.dumps({"roster":roster}), encoding="utf-8")
            data = json.loads(handler.call()[2])
            self.assertEqual(data["reviews"], 1)
            self.assertEqual(data["rows"][0]["at"], first)
            self.assertEqual(data["followed"], 0)


@unittest.skipUnless(shutil.which("node"), "Node.js required for in-memory browser tests")
class BrowserProjection(unittest.TestCase):
    def run_js(self, *parts):
        result = subprocess.run(["node", "-"], input="\n".join(parts), capture_output=True,
                                encoding="utf-8", timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_strategy_change_reuses_twelve_cards_and_clears_old_evidence(self):
        market = _status(fixture(row("DEV_WATCHER")))
        old = _status(dict(balance_snapshot(), roster=ORIGINAL, scans=[row(roster=ORIGINAL)]))
        js = (WEB / "app.js").read_text("utf-8").split("document.addEventListener('click'")[0]
        self.run_js("const page="+json.dumps((WEB / "index.html").read_text("utf-8"))+";",
                    "const current="+json.dumps(market)+",original="+json.dumps(old)+";", r"""
const assert=require('node:assert/strict'),nodes=new Map();
function node(id){
  return {id,children:[],dataset:{},classList:{toggle(){}},appendChild(child){
    this.children.push(child);nodes.set(child.id,child);
  }};
}
for(const m of page.matchAll(/\bid="([^"]+)"/g))nodes.set(m[1],node(m[1]));
const document={querySelectorAll:()=>[],querySelector:()=>node(''),createElement:()=>node(''),
  getElementById:id=>nodes.get(id)};
const window={scrollTo(){}},fetch=()=>assert.fail('Unexpected network request');
Date.now=()=>1800000000000;
""",js,r"""
supervisor={state:'running',at:Date.now()/1000,run_id:'active',worker_pid:500};
hasConnection=true;
historyRows=[...original.scans,...current.scans];
for(const next of [original,current,original,current]){
  statusData=next;
  switchView('workers');updateHealth();
  const cards=teams.flatMap(t=>$('team-'+t).children);
  assert.equal(cards.length,12);
  assert.equal(new Set(cards.map(c=>c.id)).size,12);
  const copy=cards.map(c=>c.innerHTML).join(' ');
  for(const name of Object.values(next.role_labels))assert.ok(copy.includes(name),name);
  switchView('checks');updateHealth();
  const evidence=$('evidenceChecks').innerHTML;
  assert.match($('checkTotal').textContent,/of the last 1 review /);
  if(next===current){
    assert.match($('strategyLabel').textContent,/Strength and pool stability/);
    assert.match(evidence,/Price strength.*Pool stability.*Holder stability.*Risk flag/);
    assert.match($('screenRule').textContent,/Holder stability/);
    assert.doesNotMatch(evidence+copy,/Social connections|Telegram|TG Scanner|X Sentiment|Dev Check/);
  }else{
    assert.match($('strategyLabel').textContent,/Original strategy/);
    assert.match(evidence,/Telegram/);
    assert.doesNotMatch(evidence+copy,/Holder stability|Pool stability|Price strength/);
  }
}
""")

    def test_status_card_recounts_market_roles_and_rejects_a_stale_session(self):
        status = _status(fixture(row("DEV_WATCHER")))
        live = dict(status, connected=True, votersReady=True, armed=True, walletMode="Automatic swaps")
        script = json.dumps((WEB / "decision_review.js").read_text("utf-8"))
        self.run_js(DOM, "require('node:vm').runInNewContext("+script+",{window,document,Date});",
                    "const current="+json.dumps(live)+";",
                    "const passed="+json.dumps(_scan(row("X_SENTIMENT","TG_SCANNER")))+";", r"""
const draw=changes=>window.pipDecisionReview(root,{...current,...changes});
draw({});
assert.equal(text('score'),'11/12 YES');
assert.match(text('status'),/Required check blocked/);
assert.match(text('reasons'),/Holder stability.*issuer warning/i);
assert.doesNotMatch(visible(root),/Telegram|X Sentiment|Dev Check|Below 10|Vote passed/);
draw({scans:[passed]});
assert.match(text('status'),/Vote passed/);
for(const changes of [{roster:'flip12-v1'}, {portfolio:{...current.portfolio,as_of:now-31}},
    {scans:[{...passed,roster:'flip12-v1'}]}, {scans:[{...passed,market_at:now+1}]},
    {scans:[{...current.scans[0],approved:true}]},
    {scans:[{...passed,vote_path:{...passed.vote_path,required_no:['DEV_WATCHER']}}]}]){
  draw(changes);assert.equal(text('score'),'—');assert.doesNotMatch(text('status'),/Vote passed/);
}
""")

    def test_main_view_separates_the_active_and_recorded_strategy(self):
        status = _status(fixture(row("DEV_WATCHER")))
        old = _scan(row(roster=ORIGINAL, cycle=13))
        js = (WEB / "app.js").read_text("utf-8").split("document.addEventListener('click'")[0]
        self.run_js(FIXTURE, js, "statusData="+json.dumps(status)+";const saved="+json.dumps(old)+";",
                    "Date.now=()=>"+str(NOW*1000)+";", r"""
supervisor={state:'running',at:Date.now()/1000,run_id:'active',worker_pid:500};
hasConnection=true;
const current=scans()[0];
assert.ok(armed());
assert.match(strategyLabel(),/Strength and pool stability/);
assert.equal(workerStatus().length,12);
assert.deepEqual(Object.keys(labels).map(name=>roleLabel(name)),Object.values(statusData.role_labels));
assert.equal(roleLabel('DEV_WATCHER',saved),'Dev Check');
assert.equal(sourceSummary().items[2].state,'Risk flag');
assert.equal(sourceSummary().items[0].state,'Complete');
assert.equal(sourceSummary().items[1].state,'Complete');
assert.match(compactReason(current),/Holder stability.*Issuer warning/);
assert.match(quorumHistory([saved,current],true).reply,/Best of 1 recent/);
for(const show of [()=>voteDetails(current),()=>openSource('strength'),()=>openSource('depth'),
    ()=>openSource('holders'),()=>openPanel('sources'),()=>openPanel('voters')]){
  show();assert.doesNotMatch(nodes.modalBody.innerHTML,/Telegram|TG Scanner|Dev Check|X Sentiment|Connect Social/);
}
voteDetails(current);
assert.match(nodes.modalBody.innerHTML,/Holder stability.*Required.*Issuer warning/);
assert.equal((nodes.modalBody.innerHTML.match(/class="voter"/g)||[]).length,12);
voteDetails(saved);
assert.match(nodes.modalBody.innerHTML,/X Sentiment/);
assert.doesNotMatch(nodes.modalBody.innerHTML,/Holder stability|Price strength/);
statusData.portfolio.entry_strategy='flip12-v1';
assert.ok(!armed());assert.equal(walletMode(),'Verify wallet');
assert.doesNotMatch(strategyLabel(),/Strength and pool stability/);
""")
