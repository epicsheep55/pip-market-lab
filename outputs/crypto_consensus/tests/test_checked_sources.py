"""Offline checks for the same public diagnostics in current and saved reports."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from core.review_summary import ReviewSummary
from core.storage import encode, write
from dashboard.health import entry_session, stops_active
from dashboard.report import report_html
from dashboard.server import _scan, _status, handler, recent, snapshot
from tests import test_dashboard_readiness as readiness, test_decision_review as card, test_server
from tests.test_dashboard import snapshot as fixture, view
from tests.test_server import ballot


class CheckedSources(unittest.TestCase):
    def test_raw_wallet_conflicts_never_project_active_entries_or_enable_stops(self):
        clock = readiness.NOW
        active = readiness.ACCOUNT | dict(halt_until=0, armed=True, equity=9,
                                          protective_stops_active=False, stale=[])
        self.assertTrue(entry_session(active, clock))
        for change in ({"halt_until": "0"}, {"halt_until": False}, {"pending": 0},
                       {"protective_stops_active": True}, {"stale": None}, {"stale": [False]},
                       {"positions": [{"stale": True}]}, {"positions": [None]}):
            with self.subTest(change=change):
                wallet = active | change
                state = readiness.monitored() | {"portfolio": wallet}
                projected = _status(state)["portfolio"]
                self.assertIsNone(projected["armed"])
                self.assertFalse(entry_session(wallet, clock))
                self.assertFalse(stops_active(projected, clock))
                self.assertTrue(wallet["armed"])
        self.assertTrue(stops_active(_status(readiness.monitored())["portfolio"], clock))

    def test_summary_needs_a_live_verified_profile_and_only_exposes_counters(self):
        row = ballot(1, roster="flip12-v1", reference_only=False)
        counts = ReviewSummary().observe([row])
        self.assertEqual(counts["both_vetoes_passed"], 0)
        data = readiness.monitored() | {"review_summary": counts | {"extra": "@private"}}
        self.assertEqual(_status(data)["review_summary"], counts)
        for invalid in ({"paper": True}, {"portfolio": {"risk_unverified": True}},
                        {"review_summary": counts | {"complete": 200}}):
            self.assertNotIn("review_summary", _status(data | invalid))

    def test_followups_keep_only_valid_aggregates_in_a_verified_real_profile(self):
        counts = dict(tokens=2, approvals=0, median_gap_pct=3.2,
                      five=dict(due=2, matched=1, higher=0, median_move_pct=-1.4),
                      fifteen=dict(due=1, matched=0, higher=0, median_move_pct=None))
        extra = counts | {"private": "redacted", "five": counts["five"] | {"raw": "redacted"}}
        data = readiness.monitored() | {"followups": extra}
        self.assertEqual(_status(data)["followups"], counts)
        for change in ({"paper": True}, {"portfolio": {"risk_unverified": True}},
                       {"followups": counts | {"approvals": 3}},
                       {"followups": counts | {"fifteen": counts["fifteen"] | {"median_move_pct": 0}}}):
            self.assertNotIn("followups", _status(data | change))

    @unittest.skipUnless(card.NODE, "Node.js is optional for the offline dashboard test")
    def test_served_review_panel_updates_on_health_loss_and_recovery(self):
        # Exercise the actual HTTP handler through byte streams without opening a port.
        with tempfile.TemporaryDirectory() as temp:
            request = test_server.ObservationHandlerTests()
            request.reader = handler(Path(temp))
            def asset(path, mime):
                status, headers, body = request.call(path)
                self.assertEqual(status, 200)
                self.assertEqual(headers.get_content_type(), mime)
                self.assertEqual(headers.get("Cache-Control"), "no-store")
                return body.decode("utf-8")
            html = asset("/wallet", "text/html")
            self.assertLess(html.index('src="/decision_review.js"'), html.index('src="/app.js"'))
            self.assertIn('id="decisionReview" hidden', html)
            self.assertIn('href="/decision_review.css"', html)
            self.assertIn("#decisionReview", asset("/decision_review.css", "text/css"))
            panel = asset("/decision_review.js", "text/javascript")
            app = asset("/app.js", "text/javascript").split("document.addEventListener('click'")[0]
        state = readiness.monitored()
        row = ballot(state["cycle"], at=state["at"], roster="flip12-v1", reference_only=False)
        next(v for v in row["votes"] if v["agent"] == "RUG_GUARD")["reason"] = "mint authority on"
        state.update(scans=[row], review_summary=ReviewSummary().observe([row]))
        payload = {"status": _status(state), "supervisor": readiness.SUPERVISOR,
                   "guardian": readiness.GUARDIAN | {"linked": True}}
        fixture_js = """
const nodes = new Map([['decisionReview', root]]);
document.querySelectorAll = () => [];
document.querySelector = () => ({classList:{toggle(){}}});
document.getElementById = id => {
  if (!nodes.has(id)) nodes.set(id, {classList:{toggle(){}}, dataset:{}});
  return nodes.get(id);
};
globalThis.fetch = () => assert.fail('No network in a dashboard test');
root.hidden = true;
"""
        verify = """
statusData = fixture.status; supervisor = fixture.supervisor; guardian = fixture.guardian;
hasConnection = true; updateHealth();
assert.equal(root.hidden, false);
assert.equal(text('score'), '11/12 YES');
assert.match(text('reasons'), /mint authority/i);
assert.match(text('status'), /stops only/i);
const disclosure = one('details');
disclosure.open = true; one('summary').focus();
hasConnection = false; updateHealth();
assert.equal(text('score'), '—');
assert.equal(document.activeElement, one('summary'));
hasConnection = true; updateHealth();
assert.equal(one('details'), disclosure);
assert.equal(disclosure.open, true);
assert.equal(text('score'), '11/12 YES');
const renderer = window.pipDecisionReview;
window.pipDecisionReview = () => {throw Error('synthetic render error')};
updateHealth(); assert.equal(root.hidden, true);
window.pipDecisionReview = renderer;
updateHealth(); assert.equal(root.hidden, false);
"""
        script = "\n".join((card.DOM, fixture_js, panel, "const fixture = " + json.dumps(payload) + ";",
                            "(() => {", app, verify, "})();"))
        result = subprocess.run([card.NODE, "-"], input=script, capture_output=True,
                                encoding="utf-8", timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_malformed_faults_cannot_claim_a_clean_ballot(self):
        for faults in ([{}], None, "timeout", [""]):
            row = ballot(2, roster="flip12-v1", faults=faults)
            result = _scan(row)
            self.assertEqual(result["faults"], ["Unverified fault record"])
            self.assertNotIn("vote_path", result)
            self.assertEqual(result["votes"], row["votes"])

    def test_private_details_in_faults_events_and_fills_are_hidden(self):
        state = fixture()
        state["events"] = ["chat_id=123456789"]
        state["scans"][0]["faults"] = ["user id 123456789"]
        state["portfolio"]["history"][0]["action"] = "Bearer private"
        for surface in (encode(_status(state)), report_html(state, state["supervisor"]),
                        view(state, 180, 52), view(state, 90, 24)):
            self.assertNotIn("123456789", surface)
            self.assertNotIn("Bearer private", surface)

    def projections(self, row, sources):
        state = fixture() | {"scans": [row], "sources": sources}
        original = deepcopy(state)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            write(root / "status.json", state)
            (root / "decisions.jsonl").write_text(encode(row) + "\n", encoding="utf-8")
            public = snapshot(root)["status"]
            history, = recent(root)
        page = report_html(state, state["supervisor"])
        terminal = view(state, 180, 52)
        self.assertEqual(state, original)
        self.assertEqual(public["scans"][0]["votes"], history["votes"])
        return public, history, page, terminal

    def test_private_feed_details_stay_out_of_all_views_including_copied_reasons(self):
        sources = {"GMGN": "https://private.invalid/feed", "Jupiter": "Bearer private",
                   "DexScreener": "retry @private", "X": "x.com/private", "SOL": "Kraken"}
        row = ballot(1, tg_status="@private", x_status="User @private",
                     mint_check="https://private.invalid/mint", faults=["lookup @private"],
                     action="Lookup //private.invalid/failed")
        reasons = {"TG_SCANNER": "Member mode · waiting for group access @private",
                   "X_SENTIMENT": "x.com/private", "DEV_WATCHER": "key=private",
                   "RUG_GUARD": "https://private.invalid/audit"}
        for vote in row["votes"]:
            if vote["agent"] in reasons:
                vote["reason"] = reasons[vote["agent"]]
        public, history, page, terminal = self.projections(row, sources)
        for output in (encode(public), encode(history), page, terminal):
            self.assertNotIn("private", output)
            self.assertIn("Details unavailable", output)
        self.assertEqual(public["sources"], {"SOL": "Kraken"})
        for before, after in zip(row["votes"], history["votes"], strict=True):
            self.assertEqual(after, before | {"reason": "Details unavailable"}
                             if before["agent"] in reasons else before)
        self.assertEqual(history["vetoes"], ["RUG_GUARD"])
        self.assertEqual(history["yes"], 11)
        self.assertFalse(history["approved"])

    def test_exact_legal_reasons_and_source_details_survive_unchanged(self):
        sources = {"GMGN": "off · connect a read-only key", "Jupiter": "Quote expired",
                   "BTC": "Coinbase", "SOL": "Kraken"}
        row = ballot(1, roster="flip12-v1")
        details = {"TG_SCANNER": "12 independent authors, +30% activity, 0% suspect, 1 forwarded",
                   "X_SENTIMENT": "Weir result incomplete · too few eligible posts to finish",
                   "RUG_GUARD": ("Missing verified pool data, " * 17 + "no recent sale")}
        for vote in row["votes"]:
            if vote["agent"] in details:
                vote["reason"] = details[vote["agent"]]
        public, history, page, terminal = self.projections(row, sources)
        self.assertEqual(public["sources"], sources)
        self.assertEqual(history["votes"], row["votes"])
        self.assertTrue(history["vote_path"]["vetoed"])
        for reason in details.values():
            self.assertIn(reason, page)
        for reason in (*sources.values(), details["TG_SCANNER"], details["X_SENTIMENT"]):
            self.assertIn(reason, terminal)
