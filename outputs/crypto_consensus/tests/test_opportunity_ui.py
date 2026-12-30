"""Offline checks for presentation-only scanner diagnostics and the scan clock."""
import unittest

from core.opportunities import opportunity_summary
from dashboard.health import coverage_rows, review_context, source_text
from dashboard.server import _scan, _status
from tests import test_quorum_ui as ui


class OpportunityPresentation(unittest.TestCase):
    def test_exact_counts_survive_the_public_filter(self):
        sources = {"Telegram growth": "14 tracking · 8 measured · 3 rising · 2 flagged",
                   "Pool search": "19 active · 3 direct USDC · 2 repeats deferred",
                   "Trade samples": "3/3 with a recent sale · primary limited for 1 · backup data for 1",
                   "X selection": "0/3 eligible · 0 veto-free quotes · best 0/10 before social",
                   "Sniper entry": "1/3 chart ready · 1 routes checked",
                   "Scan timing": "8.2s elapsed · 30s target · 3 reviews"}
        self.assertEqual(_status({"sources": sources})["sources"], sources)
        for label, value in sources.items():
            self.assertEqual(source_text(label, value), value)
            for suffix in (" ", " · @group", "\n", " private details"):
                self.assertEqual(source_text(label, value + suffix), "Details unavailable")
        self.assertEqual(coverage_rows(sources), [])

    def test_preliminary_search_and_final_counts_can_differ(self):
        row = {"sniper_trigger": "Entry trigger met", "quote_coverage": True,
               "votes": [], "vetoes": [], "faults": []}
        for scan in (row, {**row, "quote_coverage": False}):
            sources = opportunity_summary([scan], eligible=1)
            self.assertEqual(_status({"sources": sources})["sources"], sources)

    def test_rejects_out_of_range_or_contradictory_summaries(self):
        incorrect = {
            "Telegram growth": ["4 tracking · 1 measured · 2 rising · 0 flagged"],
            "X selection": ["4/3 eligible · 0 veto-free quotes · best 9/10 before social",
                            "0/7 eligible · 0 veto-free quotes · best 0/10 before social",
                            "0/2 eligible · 3 veto-free quotes · best 11/10 before social"],
            "Sniper entry": ["2/1 chart ready · 0 routes checked", "0/6 chart ready · 7 routes checked"],
            "Pool search": ["1 active · 2 direct USDC · 0 repeats deferred",
                            "2 active · 1 direct USDC · -1 repeats deferred", "no check"],
            "Trade samples": ["1/0 with a recent sale · primary limited for 1 · backup data for 0",
                              "2/3 with a recent sale · primary limited for 1 · backup data for 4",
                              "0/1 with a recent sale · primary limited for 2 · backup data for 0"],
            "Scan timing": ["8.2s elapsed · 1s target · 3 reviews", "8.2s elapsed · 301s target · 3 reviews",
                            "8.2s elapsed · 60s target · 7 reviews", "-1.2s elapsed · 60s target · 2 reviews"],
        }
        for label, values in incorrect.items():
            for value in values:
                with self.subTest(label=label, value=value):
                    self.assertEqual(_status({"sources": {label: value}})["sources"], {})

    def test_recorded_context_cannot_replace_coverage_or_a_ballot(self):
        fields = {"sniper_trigger": "Entry trigger met", "tg_growth": "Group · Rising +13 · buying confirmed"}
        self.assertEqual(review_context(fields), fields)
        output = _scan({"votes": [], "vetoes": [], **fields})
        self.assertEqual(review_context(output), fields)
        self.assertEqual(coverage_rows(output), [])
        self.assertEqual(output["votes"], [])
        for bad in ("Entry trigger met · test", "Group · Rising +1 · @user", "YES", {}, [], None):
            self.assertEqual(review_context({"sniper_trigger": bad, "tg_growth": bad}), {})


@unittest.skipUnless(ui.NODE, "Node.js is needed for offline dashboard checks")
class OpportunityPanels(unittest.TestCase):
    run_js = ui.QuorumUITests.run_js

    def test_checks_show_diagnostics_without_adding_evidence(self):
        self.run_js(r"""
        for(const key of ['checkedAt','guardianStatus','guardianInfo','processStatus','processInfo',
            'sessionStatus','sessionInfo','haltStatus','coverageCaption','evidenceChecks','marketChecks',
            'checkTotal'])nodes[key]={dataset:{}};
        currentView='checks';
        const row={...sample(['SNIPER_EXEC'],[tgRole,xRole]),quote_coverage:false,
          tg_status:'Bot not a group member',tg_growth:'Channel · Rising +13 · buying confirmed',
          sniper_trigger:'Entry trigger met',quote_check:'No sell quote',
          x_status:'Search saved · no qualifying gap to 10'};
        const feeds={'Telegram growth':'8 tracking · 4 measured · 1 rising · 1 flagged',
          'Sniper entry':'1/1 chart ready · 0 routes checked',
          'Pool search':'9 active · 1 direct USDC · 2 repeats deferred',
          'Trade samples':'1/1 with a recent sale · primary limited for 1 · backup data for 1',
          'Scan timing':'8.2s elapsed · 30s target · 1 reviews',
          'X selection':'0/1 eligible · 0 veto-free quotes · best 0/10 before social'};
        statusData={sources:feeds,scans:[row],portfolio:{risk_mode:'fixed'},limits:fixed,paper:false};
        const before=JSON.stringify(statusData);
        drawChecks();
        for(const value of Object.values(feeds))assert.ok(nodes.evidenceChecks.innerHTML.includes(value));
        assert.match(nodes.evidenceChecks.innerHTML,/Public member counts need no invite/);
        assert.match(nodes.evidenceChecks.innerHTML,/Direct USDC pools may need fewer accounts/);
        assert.match(nodes.coverageCaption.textContent,/0 of 6 checks/);
        openSource('tg');
        let html=nodes.modalBody.innerHTML;
        assert.match(html,/No invite needed/);
        assert.match(html,/cannot give TG Scanner a YES or trigger a purchase/);
        assert.match(html,/Channel · Rising \+13/);
        assert.match(html,/Pool activity<\/dt><dd>buying confirmed/);
        assert.match(html,/Needs invite · TG Scanner voted NO/);
        assert.doesNotMatch(html,/TG Scanner voted YES/);
        openSource('x');
        html=nodes.modalBody.innerHTML;
        assert.ok(html.includes(feeds['X selection']));
        assert.match(html,/no qualifying gap to 10/);
        assert.match(html,/both veto checks clear/);
        openSource('quote');
        html=nodes.modalBody.innerHTML;
        assert.ok(html.includes(feeds['Sniper entry']));
        assert.match(html,/No sell quote/);
        assert.match(html,/1% impact/);
        assert.match(html,/95% minimum return/);
        assert.match(html,/Pip keeps your wallet address out of the preview/);
        assert.match(html,/Entry chart<\/dt><dd>Entry trigger met/);
        assert.match(html,/Sniper vote<\/dt><dd>NO/);
        voteDetails(row);
        html=nodes.modalBody.innerHTML;
        assert.match(html,/Growth study · no vote/);
        assert.match(html,/Jupiter quote<\/dt><dd>No sell quote/);
        assert.match(html,/Entry chart<\/dt><dd>Entry trigger met/);
        assert.equal(JSON.stringify(statusData),before);
        """)

    def test_chart_and_route_do_not_create_a_vote(self):
        self.run_js(r"""
        const row={...sample(),sniper_trigger:'Entry trigger met',quote_coverage:true};
        assert.deepEqual(sniperDetails(row),[['Entry chart','Entry trigger met'],['Sniper vote','YES']]);
        for(const fields of [{votes:[]},{faults:['offline']},{quote_coverage:false},
            {sniper_trigger:'Need recent closes'},{sniper_trigger:'Outside momentum range'}])
          assert.equal(sniperDetails({...row,...fields}).length,1);
        assert.deepEqual(sniperDetails(sample()),[]);
        assert.deepEqual(growthDetails(sample()),[]);
        assert.doesNotMatch(publicContext({tg_growth:'<script> · <script> · <script>'}),/<script>/);
        """)

    def test_excess_impact_takes_priority_over_skipped_exit_lookup(self):
        self.run_js(r"""
        const src=inputFor('SNIPER_EXEC');
        const rows=['Impact 1.01% exceeds the 1% cap on entry · exit quote skipped',
          'Impact 1.00009% exceeds the 1% cap on entry · exit quote skipped',
          'Impact 2.31% exceeds the 1% cap'].map(quote_status=>({quote_status,quote_coverage:false}));
        for(const row of rows)assert.equal(evidenceFor(src,row).state,'Risk flag');
        rows.push({quote_coverage:true});
        const item=sourceReview(src,rows);
        assert.equal(item.state,'Risk flag');
        assert.equal(item.count,1);
        assert.match(evidenceHint(item,rows),/Price impact over limit/);
        assert.equal(evidenceState(false,'Quote skipped · waiting for size'),'Skipped');
        """)

    def test_new_and_legacy_countdowns(self):
        self.run_js(r"""
        Date.now=()=>1000*1012;
        statusData={interval:30,at:1008,next_scan_at:1030};
        assert.equal(secondsUntilScan(),18);
        openPanel('system');
        assert.match(nodes.modalBody.innerHTML,/30s target between starts/);
        Date.now=()=>1000*1033;
        assert.equal(secondsUntilScan(),0);
        for(const invalid of [undefined,'1040',-3,1000,99999,NaN,null]){
          statusData.next_scan_at=invalid;
          assert.equal(secondsUntilScan(),5);
          assert.equal(scanIntervalLabel(),'30s after each batch');
        }
        """)
