"""Only public counters and vetted ballot results belong on the Telegram panel."""
from __future__ import annotations

import unittest

from dashboard.health import coverage_rows, source_text
from dashboard.server import _status
from data.tg_stream import TELEGRAM_STATUSES
from tests import test_quorum_ui as ui


class GuestSummaries(unittest.TestCase):
    def test_snapshot_and_local_summaries_keep_only_bounded_counters(self):
        groups, posts = "Telegram groups", "Telegram opt-ins"
        for label, values in (
            (groups, ["0 verified discussions · 0 linked", "1 verified discussions · 1 linked",
                      "24 verified discussions · 21 linked"]),
            (posts, ["0 accepted in 10 min", "1 accepted in 10 min", "3000 accepted in 10 min"]),
        ):
            for value in values:
                self.assertEqual(_status({"sources": {label: value}})["sources"], {label: value})
                self.assertEqual(source_text(label, value), value)
                other = posts if label == groups else groups
                self.assertEqual(_status({"sources": {other: value}})["sources"], {})
        for value in ("0 verified discussions · 1 linked", "25 verified discussions · 1 linked",
                      "12 verified discussions · 13 linked", "-1 verified discussions · 0 linked",
                      "01 verified discussions · 0 linked", "01 accepted in 10 min", "3001 accepted in 10 min",
                      "١ accepted in 10 min", "1 accepted in 10 min\n", "7 accepted in 10 min @private",
                      " private field", "1 accepted in 10 min ", "Bearer test", "chat_id -1000123456789",
                      False, 14, None, [], {}, "A" * 44):
            with self.subTest(value=value):
                projected = _status({"sources": {groups: value, posts: value}})
                self.assertEqual(projected["sources"], {})
                for label in (groups, posts):
                    self.assertEqual(source_text(label, value), "Details unavailable")

    def test_guest_stream_protects_identities_and_has_no_effect_on_token_coverage(self):
        label = "Telegram stream"
        prefix = "Guest Mode · "
        for detail in ("receiving opt-ins", "guest privacy check failed", "guest poll unavailable",
                       "guest profile invalid", "guest configuration changed", "guest setting unavailable",
                       *TELEGRAM_STATUSES, *(f"warming up ({i}/10 min)" for i in range(10))):
            self.assertEqual(source_text(label, prefix + detail), prefix + detail)
        for detail in ("warming up (10/10 min)", "warming up (01/10 min)", "guest poll unavailable · @user",
                       "receiving opt-ins · -1000012345678", "unknown text", "<script>"):
            self.assertEqual(source_text(label, prefix + detail), prefix + "unavailable")
        for detail in ("collecting authorized posts", "collecting posts unavailable", *TELEGRAM_STATUSES):
            self.assertEqual(source_text(label, detail), detail)
        for detail in ("login @private", "chat_id 123", "user id 42", "-1001234567", "key=hidden"):
            self.assertEqual(_status({"sources": {label: detail, "Telegram": detail,
                                                  "Channel sizes": detail}})["sources"], {})
            self.assertEqual(coverage_rows({"tg_status": detail}), [])
        self.assertEqual(coverage_rows({"Telegram opt-ins": "3000 accepted in 10 min", "tg_members": 50000}), [])


@unittest.skipUnless(ui.NODE, "Node.js is needed for offline UI checks")
class GuestEvidencePanel(unittest.TestCase):
    run_js = ui.QuorumUITests.run_js

    def test_progress_and_mixed_group_states_do_not_grant_coverage(self):
        self.run_js(r"""
        const src=inputFor(tgRole);
        const feeds={'Channel sizes':'Bot verified · public sizes and guest opt-ins',
          'Telegram stream':'Guest Mode · warming up (7/10 min)',
          'Telegram groups':'3 verified discussions · 1 linked','Telegram opt-ins':'120 accepted in 10 min'};
        statusData={sources:feeds,portfolio:{risk_mode:'fixed'},limits:fixed,paper:false};
        const row=detail=>({...sample([],[tgRole]),tg_status:detail,tg_members:15000});
        const rows=[row('Guest Mode · warming up (10m)'),row('No verified public discussion'),
                    row('No public Telegram link')];
        statusData.scans=rows;
        assert.deepEqual(connectionRows(feeds).map(([,v])=>v),Object.values(feeds));
        assert.equal(sourceReview(src).count,0);
        assert.equal(sourceReview(src).state,'Warming up');
        assert.match(evidenceHint(sourceReview(src),rows),/7\/10 min observed/);
        assert.equal(sourceReview(src,rows.slice(1)).state,'No group');
        assert.equal(sourceReview(src,[...rows.slice(1),row('No opt-ins for this mint')]).state,'No opt-ins');
        assert.equal(sourceReview(src,[row('needs two active 5m windows')]).state,'Collecting');
        assert.equal(sourceReview(src,[row('Public group unavailable')]).state,'Unavailable');
        assert.equal(sourceReview(src,[row('Guest Mode · guest privacy check failed')]).state,'Unavailable');
        assert.equal(sourceReview(src,[row('Channel sizes only · no post sample')]).state,'Sizes only');
        assert.equal(sourceReview(src,[]).state,'No reviews');
        const before=JSON.stringify(statusData);
        openSource('tg');
        assert.equal(JSON.stringify(statusData),before);
        const html=nodes.modalBody.innerHTML;
        for(const value of Object.values(feeds))assert.ok(html.includes(value));
        assert.match(html,/0 of 3/);
        assert.match(html,/TG Scanner voted NO/);
        assert.doesNotMatch(html,/TG Scanner voted YES/);
        assert.match(html,/15,000 public members/);
        assert.match(html,/5 or more posts from at least 3 authors/);
        assert.match(html,/10 independent authors/);
        assert.match(html,/25% author growth/);
        assert.match(html,/25% suspect/);
        assert.match(html,/Connect Social[.]cmd/);
        assert.match(html,/choose <strong>9<\/strong>/);
        """)

    def test_coverage_and_vote_are_distinct_even_with_many_contributions(self):
        self.run_js(r"""
        const status={'Telegram stream':'Guest Mode · receiving opt-ins','Telegram opt-ins':'60 accepted in 10 min'};
        statusData={sources:status,portfolio:{risk_mode:'fixed'},limits:fixed,paper:false};
        function panel(row){
          statusData.scans=[{...row,tg_status:'activity observed'}];
          openSource('tg');
          return nodes.modalBody.innerHTML;
        }
        assert.match(panel(sample([tgRole])),/Complete · TG Scanner voted NO/);
        assert.match(panel(sample()),/Complete · TG Scanner voted YES/);
        const measured=sample([tgRole]);
        measured.votes.find(v=>v.agent===tgRole).reason='8 independent authors, +30% activity, 20% suspect, 0 forwarded, no X comparison';
        assert.match(panel(measured),/voted NO · 8 independent authors, \+30% growth, 20% suspect/);
        const passed=sample();
        passed.votes.find(v=>v.agent===tgRole).reason='10 independent authors, +30% activity, 20% suspect, 0 forwarded, no X comparison';
        assert.match(panel(passed),/voted YES · 10 independent authors, \+30% growth, 20% suspect · No X comparison/);
        passed.votes.find(v=>v.agent===tgRole).reason='10 independent authors, +30% activity, 20% suspect, 0 forwarded, 2 X copies excluded';
        assert.doesNotMatch(panel(passed),/No X comparison/);
        measured.votes.find(v=>v.agent===tgRole).reason='@private';
        assert.doesNotMatch(panel(measured),/@private/);
        for(const invalid of [{...sample(),tg_coverage:false},{...sample(),faults:['fail']},
                              {...sample(),yes:11},{...sample(),votes:[]}]){
          assert.doesNotMatch(panel(invalid),/TG Scanner voted YES/);
        }
        assert.deepEqual(connectionRows({'Channel sizes':'Bot verified · public channel sizes only'}),
                         [['Telegram','Bot verified · public channel sizes only']]);
        """)
