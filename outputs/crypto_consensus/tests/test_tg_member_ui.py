"""Public Telegram membership results are independent of a token's evidence and vote."""
from __future__ import annotations

import unittest

from dashboard.health import coverage_rows, source_text
from dashboard.server import _status
from data.tg_stream import TELEGRAM_STATUSES
from tests import test_quorum_ui as ui


class MemberSummaries(unittest.TestCase):
    def test_public_group_totals_cannot_enroll_more_than_verified(self):
        label = "Telegram groups"
        for total, active in ((0, 0), (1, 0), (3, 1), (24, 24)):
            value = f"{total} verified discussions · {active} enrolled"
            self.assertEqual(source_text(label, value), value)
            self.assertEqual(_status({"sources": {label: value}})["sources"], {label: value})
        for value in ("0 verified discussions · 1 enrolled", "25 verified discussions · 0 enrolled",
                      "4 verified discussions · 5 enrolled", "2 verified discussions · -1 enrolled",
                      "02 verified discussions · 0 enrolled", "1 verified discussions · 01 enrolled",
                      "4 verified discussions · 2 enrolled @group", "2 verified discussions · ١ enrolled",
                      "2 verified discussions · 1 enrolled · 33 linked", "1 verified discussions · 0 enrolled "):
            self.assertEqual(source_text(label, value), "Details unavailable")
            self.assertEqual(_status({"sources": {label: value}})["sources"], {})

    def test_only_known_stream_states_and_eligible_diagnostics_are_shown(self):
        label = "Telegram stream"
        prefix = "Member mode · "
        for value in ("Bot verified · public sizes and member opt-ins", "Member mode or privacy unverified"):
            self.assertEqual(source_text("Channel sizes", value), value)
            self.assertEqual(source_text("Channel sizes", value + " · raw group"), "Details unavailable")
        for detail in ("waiting for group access", "receiving opt-ins", *TELEGRAM_STATUSES,
                       *(f"warming up ({i}/10 min)" for i in range(10))):
            self.assertEqual(source_text(label, prefix + detail), prefix + detail)
        for detail in ("warming up (10/10 min)", "warming up (02/10 min)",
                       "waiting for group access · @someone", "unknown group", "-1000199999999", "<script>"):
            self.assertEqual(source_text(label, prefix + detail), prefix + "unavailable")
        for detail in ("Bot not a group member", "Group membership unverified",
                       prefix + "warming up (10m)", *(prefix + status for status in TELEGRAM_STATUSES)):
            self.assertEqual(coverage_rows({"tg_status": detail}), [("Telegram", False, detail)])
            summary = "0/2 complete · " + detail
            self.assertEqual(source_text("Telegram", summary), summary)
        for bad in ("Bot not a group member @private", "Group membership unverified · -1000199999999",
                    prefix + "raw group", "0/2 complete · " + prefix + "unknown reason"):
            self.assertEqual(coverage_rows({"tg_status": bad}), [])
        self.assertEqual(coverage_rows({"Telegram groups": "5 verified discussions · 3 enrolled",
                                        "Telegram opt-ins": "300 accepted in 10 min", "tg_members": 20000}), [])


@unittest.skipUnless(ui.NODE, "Node.js is needed for offline dashboard checks")
class MemberEvidencePanel(unittest.TestCase):
    run_js = ui.QuorumUITests.run_js

    def test_waiting_for_access_separates_connection_from_public_membership(self):
        self.run_js(r"""
        const feeds={'Channel sizes':'Bot verified · public sizes and member opt-ins',
          'Telegram stream':'Member mode · waiting for group access',
          'Telegram groups':'3 verified discussions · 0 enrolled','Telegram opt-ins':'0 accepted in 10 min'};
        const row=detail=>({...sample([],[tgRole]),tg_status:detail,tg_members:500000});
        const noGroup=row('No public Telegram link'),waiting=row('Bot not a group member');
        const rows=[waiting,row('No verified public discussion'),noGroup];
        const src=inputFor(tgRole);
        statusData={sources:feeds,scans:rows,portfolio:{risk_mode:'fixed'},limits:fixed,paper:false};
        const before=JSON.stringify(statusData);
        assert.equal(sourceReview(src).state,'Needs invite');
        assert.equal(sourceReview(src).count,0);
        assert.match(evidenceHint(sourceReview(src),rows),/Moderator must add bot/);
        assert.equal(sourceReview(src,[waiting]).state,'Needs invite');
        assert.equal(sourceReview(src,[noGroup]).state,'No group');
        assert.equal(sourceReview(src,[row('Group membership unverified')]).state,'Unavailable');
        assert.equal(sourceReview(src,[row('Member mode · bot membership changed')]).state,'Unavailable');
        assert.equal(sourceReview(src,[waiting,row('No opt-ins for this mint')]).state,'No opt-ins');
        assert.equal(sourceReview(src,[waiting,sample()]).state,'Partial');
        assert.deepEqual(connectionRows(feeds).map(([,v])=>v),Object.values(feeds));
        openSource('tg');
        const html=nodes.modalBody.innerHTML;
        for(const value of Object.values(feeds))assert.ok(html.includes(value));
        assert.match(html,/No enrolled groups yet/);
        assert.match(html,/Needs invite · TG Scanner voted NO/);
        assert.match(html,/500,000 public members/);
        assert.match(html,/0 of 3/);
        assert.doesNotMatch(html,/TG Scanner voted YES|Guest Mode/);
        assert.match(html,/moderator to add the bot as an ordinary member/);
        assert.match(html,/privacy mode on and grant no admin rights/);
        assert.match(html,/never joins or posts/);
        assert.match(html,/Only voluntary submissions count/);
        assert.match(html,/Group size alone cannot earn a YES/);
        for(const key of ['9','M','8'])assert.ok(html.includes('<strong>'+key+'</strong>'));
        assert.equal(JSON.stringify(statusData),before);
        """)

    def test_enrollment_and_accepted_totals_cannot_create_token_votes(self):
        self.run_js(r"""
        const sources={'Telegram stream':'Member mode · warming up (6/10 min)',
          'Telegram groups':'3 verified discussions · 1 enrolled','Telegram opt-ins':'250 accepted in 10 min'};
        const src=inputFor(tgRole);
        const rows=['Member mode · warming up (10m)','Bot not a group member'].map(
          detail=>({...sample([],[tgRole]),tg_status:detail}));
        statusData={sources,scans:rows,portfolio:{risk_mode:'fixed'},limits:fixed,paper:false};
        assert.equal(sourceReview(src).state,'Warming up');
        assert.match(evidenceHint(sourceReview(src),rows),/6\/10 min observed/);
        sources['Telegram stream']='Member mode · receiving opt-ins';
        rows[0].tg_status='needs two active 5m windows';
        assert.equal(sourceReview(src).state,'Collecting');
        assert.equal(sourceReview(src).count,0);
        openSource('tg');
        assert.doesNotMatch(nodes.modalBody.innerHTML,/No enrolled groups yet|TG Scanner voted YES/);
        rows[0]={...sample([tgRole]),tg_status:'activity observed'};
        openSource('tg');
        assert.match(nodes.modalBody.innerHTML,/Complete · TG Scanner voted NO/);
        rows[0]={...sample(),tg_status:'activity observed'};
        openSource('tg');
        assert.match(nodes.modalBody.innerHTML,/Complete · TG Scanner voted YES/);
        rows[0].tg_coverage=false;
        openSource('tg');
        assert.doesNotMatch(nodes.modalBody.innerHTML,/TG Scanner voted YES/);
        """)
