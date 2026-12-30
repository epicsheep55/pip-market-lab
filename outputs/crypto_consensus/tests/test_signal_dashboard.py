"""Public views of opt-in origins and market discovery, without network or wallet access."""
import unittest

from dashboard.health import context_line, coverage_rows, review_context, source_text
from dashboard.server import _scan, _status
from tests import test_quorum_ui as ui


class SignalSummaries(unittest.TestCase):
    def check_counter(self, label, good, bad):
        for detail in good:
            self.assertEqual(source_text(label, detail), detail)
            source = {label: detail}
            self.assertEqual(_status({"sources": source})["sources"], source)
            self.assertEqual(coverage_rows(source), [])
        for detail in (*bad, None, False, {}, [], 123,
                       *(good[0] + tail for tail in (" ", "\n", " @someone", " · private comment"))):
            with self.subTest(label=label, detail=detail):
                self.assertEqual(source_text(label, detail), "Details unavailable")
                self.assertEqual(_status({"sources": {label: detail}})["sources"], {})

    def test_progress_counters_are_whitelisted_and_display_only(self):
        good = {"seconds": 390, "previous": 2, "current": 4}
        base = {"tg_source":"Direct opt-ins", "votes":[], "vetoes":[]}
        row = _scan(dict(base, tg_window=good))
        self.assertEqual(row.get("tg_window"), good)
        self.assertEqual(coverage_rows(row), [])
        for update in (dict(seconds=300), dict(seconds=601), dict(previous=True),
                       dict(current=999), dict(previous=-1), dict(current="10"),
                       dict(author="private"), dict(seconds=0, previous=0)):
            self.assertNotIn("tg_window",_scan(dict(base,tg_window=good|update)))
        self.assertNotIn("tg_window",_scan(dict(base,tg_source="Verified group",tg_window=good)))
        self.check_counter("X timing", ("Early check at eight", "Deciding vote · same recent posts"),
                           ("YES", "Deciding vote + private", "Reused"))

    def test_direct_totals_never_reveal_ids_or_text(self):
        self.check_counter("Telegram direct", (
            "0 tracked · 0 accepted in 10 min", "128 tracked · 1000 accepted in 10 min",
            "2 tracked · 12 accepted in 10 min",
        ), (
            "129 tracked · 1 accepted in 10 min", "2 tracked · 1001 accepted in 10 min",
            "01 tracked · 3 accepted in 10 min", "5 tracked · 01 accepted in 10 min",
            "-3 tracked · 1 accepted in 10 min", "6 tracked · １ accepted in 10 min",
            "12 accepted in 10 min", "123456789 tracked · 0 accepted in 10 min",
        ))

    def test_flow_counts_obey_subset_constraints(self):
        self.check_counter("Flow search", (
            "0 buy-side leads · 0 volume surges · 0 selected",
            "300 buy-side leads · 300 volume surges · 6 selected",
            "3 buy-side leads · 1 volume surges · 0 selected",
        ), (
            "301 buy-side leads · 10 volume surges · 1 selected",
            "2 buy-side leads · 3 volume surges · 1 selected",
            "3 buy-side leads · 1 volume surges · 2 selected",
            "10 buy-side leads · 10 volume surges · 7 selected",
            "10 buy-side leads · 10 volume surges · 01 selected",
            "2 buy-side leads · 02 volume surges · 1 selected",
            "２ buy-side leads · 2 volume surges · 1 selected",
        ))

    def test_source_is_optional_fixed_and_cannot_raise_coverage(self):
        for source in ("Direct opt-ins", "Verified group"):
            record = {"tg_source": source, "direct_events": ["private"], "author": "hidden"}
            row = _scan({"votes": [], "vetoes": [], **record})
            self.assertEqual(review_context(row), {"tg_source": source})
            self.assertEqual(context_line(review_context(row)), "TG Scanner · " + source)
            self.assertNotIn("private", str(row))
            self.assertNotIn("hidden", str(row))
            self.assertEqual(coverage_rows(row), [])
            self.assertEqual(row["votes"], [])
        for bogus in ("Direct opt-ins · @bot", "signed in", "Verified group ", "YES", 1, {}, [], None):
            self.assertNotIn("tg_source", _scan({"votes": [], "vetoes": [], "tg_source": bogus}))
            self.assertEqual(context_line({"tg_source": bogus}), "")

    def test_direct_diagnostics_are_fixed_and_separate_from_approval(self):
        for reason in ("No direct opt-ins for this mint", "Direct opt-ins warming up (10m)",
                       "Direct mint unavailable"):
            self.assertEqual(coverage_rows({"tg_status": reason}), [("Telegram", False, reason)])
            summary = "0/3 complete · " + reason
            self.assertEqual(source_text("Telegram", summary), summary)
            for tail in (" ", " · private note", " @user", " 123"):
                self.assertEqual(coverage_rows({"tg_status": reason + tail}), [])
                self.assertEqual(source_text("Telegram", summary + tail), "Details unavailable")


@unittest.skipUnless(ui.NODE, "Node.js is needed for offline dashboard checks")
class SignalPanels(unittest.TestCase):
    run_js = ui.QuorumUITests.run_js

    def test_progress_never_claims_that_a_count_is_an_approval(self):
        self.run_js(r"""
        const item={tg_source:'Direct opt-ins',tg_window:{seconds:360,previous:3,current:10}};
        const countsText=participationDetails(item).flat().join(' ');
        assert.match(countsText,/4 min left/);
        assert.match(countsText,/3 accounts/);
        assert.match(countsText,/10 accounts before copy checks/);
        assert.doesNotMatch(countsText,/YES|approved/);
        assert.equal(participationDetails({...item,tg_source:'Verified group'}).length,0);
        item.tg_window.seconds=600;
        assert.match(participationDetails(item)[0][1],/Full 10 min/);
        item.tg_window.current='=private';
        assert.equal(participationDetails(item).length,0);
        """)

    def test_direct_evidence_is_distinct_from_public_enrollment(self):
        self.run_js(r"""
        const sources={'Telegram stream':'Member mode · receiving opt-ins',
          'Telegram groups':'4 verified discussions · 0 enrolled',
          'Telegram opt-ins':'0 accepted in 10 min',
          'Telegram direct':'20 tracked · 27 accepted in 10 min'};
        const row=tg_status=>({...sample([],[tgRole]),tg_source:'Direct opt-ins',tg_status});
        const missing=row('No direct opt-ins for this mint');
        const src=inputFor(tgRole);
        statusData={sources,scans:[missing],portfolio:{risk_mode:'fixed'},limits:fixed,paper:false};
        const before=JSON.stringify(statusData);
        assert.equal(sourceReview(src).count,0);
        assert.equal(sourceReview(src).state,'No opt-ins');
        assert.match(evidenceHint(sourceReview(src),[missing]),/Awaiting direct opt-ins/);
        assert.equal(evidenceFor(src,row('Direct opt-ins warming up (10m)')).state,'Warming up');
        assert.equal(evidenceFor(src,row('Direct mint unavailable')).state,'Unavailable');
        openSource('tg');
        const html=nodes.modalBody.innerHTML;
        for(const detail of Object.values(sources))assert.ok(html.includes(detail));
        assert.match(html,/Group opt-ins/);
        assert.match(html,/Telegram source<\/dt><dd>Direct opt-ins/);
        assert.match(html,/No opt-ins · TG Scanner voted NO/);
        assert.match(html,/never combines the two sources/);
        assert.match(html,/cannot establish public group activity/);
        assert.match(html,/10 independent authors/);
        assert.doesNotMatch(html,/Needs invite|leaves the bot’s messages unread|TG Scanner voted YES/);
        for(const key of ['9','U','8'])assert.ok(html.includes('<strong>'+key+'</strong>'));
        assert.equal(JSON.stringify(statusData),before);
        """)

    def test_saved_ballots_keep_their_original_source_and_vote(self):
        self.run_js(r"""
        statusData={sources:{},portfolio:{risk_mode:'fixed'},limits:fixed,paper:false};
        for(const tg_source of ['Direct opt-ins','Verified group']){
          const row={...sample([tgRole]),tg_source,tg_status:'activity observed'};
          statusData.scans=[row];
          openSource('tg');
          assert.match(nodes.modalBody.innerHTML,/Complete · TG Scanner voted NO/);
          assert.ok(nodes.modalBody.innerHTML.includes(tg_source));
          voteDetails(row);
          assert.ok(nodes.modalBody.innerHTML.includes('Complete · '+tg_source+' · activity observed'));
        }
        const bogus={...sample(),tg_source:'invalid source'};
        statusData.scans=[bogus];
        openSource('tg');
        assert.doesNotMatch(nodes.modalBody.innerHTML,/invalid source/);
        voteDetails(bogus);
        assert.doesNotMatch(nodes.modalBody.innerHTML,/invalid source/);
        """)

    def test_flow_discovery_and_direct_totals_cannot_grant_checks_or_votes(self):
        self.run_js(r"""
        for(const key of ['checkedAt','guardianStatus','guardianInfo','processStatus','processInfo',
            'sessionStatus','sessionInfo','haltStatus','coverageCaption','evidenceChecks','marketChecks',
            'checkTotal'])nodes[key]={dataset:{}};
        currentView='checks';
        const sources={'Flow search':'8 buy-side leads · 3 volume surges · 2 selected',
          'Telegram direct':'12 tracked · 18 accepted in 10 min'};
        const row={...sample(['VOLUME_ANALYST'],[xRole,tgRole]),volume_coverage:false};
        statusData={sources,scans:[row],portfolio:{risk_mode:'fixed'},limits:fixed,paper:false};
        const before=JSON.stringify(statusData);
        drawChecks();
        assert.match(nodes.coverageCaption.textContent,/0 of 6 checks/);
        for(const detail of Object.values(sources))assert.ok(nodes.evidenceChecks.innerHTML.includes(detail));
        openSource('volume');
        assert.ok(nodes.modalBody.innerHTML.includes(sources['Flow search']));
        assert.match(nodes.modalBody.innerHTML,/52–85% of trades/);
        assert.match(nodes.modalBody.innerHTML,/Smart Money/);
        assert.equal(JSON.stringify(statusData),before);
        """)

    def test_volume_sheet_compares_only_the_two_recorded_votes_for_each_token(self):
        self.run_js(r"""
        const smart='WHALE_TRACKER',volume='VOLUME_ANALYST';
        const whaleOnly={...sample([volume]),symbol:'A"&<',volume_coverage:true};
        whaleOnly.votes.find(v=>v.agent===smart).reason='Three large buyers';
        whaleOnly.votes.find(v=>v.agent===volume).reason='10/35 buys < 52%';
        const flowOnly={...sample([smart]),symbol:'B',volume_coverage:true};
        flowOnly.votes.find(v=>v.agent===smart).reason='One buyer <script>';
        flowOnly.votes.find(v=>v.agent===volume).reason='1.7x usual volume';
        statusData={sources:{},scans:[whaleOnly,flowOnly],portfolio:{risk_mode:'fixed'},limits:fixed,paper:false};
        const before=JSON.stringify(statusData);
        openSource('volume');
        const html=nodes.modalBody.innerHTML,sections=html.match(/<section class="flowVotes"[^]*?<\/section>/g);
        assert.equal(sections.length,2);
        assert.match(sections[0],/Smart Money<\/b>.*>YES<.*Three large buyers/);
        assert.match(sections[0],/Volume Flow<\/b>.*>NO<.*10\/35 buys &lt; 52%/);
        assert.match(sections[0],/A&quot;&amp;&lt;/);
        assert.doesNotMatch(sections[0],/One buyer/);
        assert.match(sections[1],/Smart Money<\/b>.*>NO<.*One buyer &lt;script&gt;/);
        assert.match(sections[1],/Volume Flow<\/b>.*>YES<.*1\.7x usual volume/);
        assert.doesNotMatch(html,/<script>/);
        assert.equal(JSON.stringify(statusData),before);
        openSource('tg');
        assert.doesNotMatch(nodes.modalBody.innerHTML,/class="flowVotes"/);
        """)

    def test_flow_comparison_excludes_inconsistent_old_or_incomplete_ballots(self):
        self.run_js(r"""
        const valid={...sample(),volume_coverage:true};
        assert.equal((flowVotes(valid).match(/<article>/g)||[]).length,2);
        for(const bad of [{volume_coverage:false},{legacy_roles:true},{faults:['fail']},{vetoes:['RUG_GUARD']},
                          {source:'mock'},{yes:11},{votes:[...valid.votes.slice(0,11),valid.votes[0]]},{votes:[]}])
          assert.equal(flowVotes({...valid,...bad}),'');
        const stillWaiting={...sample([],['VOLUME_ANALYST']),volume_coverage:false};
        assert.match(flowVotes(stillWaiting),/Volume Flow<\/b>.*>NO</);
        """)
