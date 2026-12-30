"""Offline checks of dashboard estimates, scanner restarts and stale session labels."""
import json
import shutil
import subprocess
import unittest
from dataclasses import replace

from dashboard.server import _scan
from tests import test_benchmark, test_cost_preview_next, test_night_dashboard, test_server


QUOTE = r"""
const cost={loss_pct:4,recovery_pct:200/49,fees_usd:.01,net_usd:.48,
            rent_included:false,usdc_price:1};
const row={source:'live',quote_coverage:true,vote_path:{watches_only:false},
           amount:.5,cost_preview:cost,at:now,cycle:2,yes:12,approved:true,entered:false,
           faults:[],symbol:'FIXTURE',mint:'M',vetoes:[],
           votes:Object.keys(labels).map(agent=>({agent,vote:'YES',confidence:88,reason:'OK'}))};
"""


@unittest.skipUnless(shutil.which("node"), "Node is needed for offline dashboard checks")
class DashboardUpdates(unittest.TestCase):
    def evaluate(self, checks):
        source = (test_night_dashboard.WEB / "app.js").read_text("utf8")
        app, marker, _ = source.partition("document.addEventListener('click'")
        self.assertTrue(marker, "Stop before browser startup or polling")
        offline = "globalThis.fetch=()=>assert.fail('No network in offline checks');\n"
        script = test_night_dashboard.START + offline + app + "\n;(async()=>{\n" + checks + "\n})();"
        result = subprocess.run(
            ["node", "-"], input=script, capture_output=True, encoding="utf8", timeout=12
        )
        self.assertEqual(result.returncode, 0, result.stderr[-1800:])

    def test_net_estimate_at_review_and_archived_replay_stay_distinct(self):
        self.evaluate(QUOTE + r"""
        const before=structuredClone(row);
        const face=boardFace({row},true);
        assert.match(face,/Estimated resale at review.*\$0\.480000.*4\.000% short.*Rent excluded/);
        $('sheet').showModal=()=>{};
        voteDetails(row);
        const text=$('modalBody').innerHTML;
        assert.match(text,/Wallet-sized quote at review/);
        assert.match(text,/Network fees, both ways.*\$0\.010000/);
        assert.match(text,/rise by 4\.082%.*fees unchanged/);
        assert.match(text,/excludes token account rent/);
        assert.doesNotMatch(text,/Saved quote recheck/);
        assert.deepEqual(row,before);
        assert.equal(quotePreview({...row,archived:true}),'');
        const surplus={...cost,loss_pct:-2,recovery_pct:0,net_usd:.51};
        assert.match(quotePreview({...row,cost_preview:surplus}),/2\.000% above cost/);
        """)

    def test_reference_missing_or_invalid_quote_cannot_show_an_estimate(self):
        self.evaluate(QUOTE + r"""
        for(const change of [{source:'mock'},{amount:0},{quote_coverage:false},{quote_coverage:1},
            {vote_path:null},{vote_path:{watches_only:true}},{vote_path:{watches_only:0}},
            {reference_only:true},{reference_only:null},{cost_preview:null},{faults:['offline']}])
          assert.equal(quotePreview({...row,...change}),'');
        for(const key of Object.keys(cost)){
          for(const value of [undefined,NaN,Infinity,null,'<img>']){
            assert.equal(quotePreview({...row,cost_preview:{...cost,[key]:value}}),'');
          }
        }
        for(const change of [{usdc_price:.99},{usdc_price:1.01},{fees_usd:-.1},
            {rent_included:true},{recovery_pct:-1},{recovery_pct:0},{net_usd:-.02}])
          assert.equal(quotePreview({...row,cost_preview:{...cost,...change}}),'');
        """)

    def test_server_projection_supplies_exact_ticket_without_private_basis(self):
        def projected(rate):
            token = replace(test_cost_preview_next.TOKEN, quote_usdc_price=rate)
            source = test_cost_preview_next.row(token)
            return _scan(test_server.ballot(2, roster="flip12-v1", **source))

        bound, unknown = projected(1.0), projected(None)
        self.assertNotIn("entry_raw", bound["cost_preview"])
        self.evaluate("const [bound,unknown]=" + json.dumps([bound, unknown]) + ";\n" + r"""
        assert.match(quotePreview(bound),/0\.42 USDC.*\$0\.006200.*\$0\.399000/);
        assert.equal(quotePreview(unknown),'');
        """)

    def test_no_automatic_swap_label_from_expired_or_future_heartbeats(self):
        fixture = test_benchmark.Comparison.fixture(True)
        test_benchmark.node("const data=" + json.dumps(fixture) + ";\n" + r"""
        const {readBenchmark:read}=require('./benchmark.js'),assert=require('node:assert/strict');
        assert.equal(read(data,510).mode,'Automatic swaps authorized');
        for(const field of ['supervisor','guardian']){
          for(const stamp of [499.9,510.1]){
            const stale=structuredClone(data);
            stale[field].at=stamp;
            assert.equal(read(stale,510).mode,'Status unverified');
          }
        }
        data.status.at=384;
        assert.equal(read(data,510).mode,'Status unverified');
        """)

    def test_restart_warning_recovers_without_reusing_access_errors(self):
        self.evaluate(r"""
        globalThis.fetch=async()=>({ok:false,status:403});
        refreshAccount=updateHealth=()=>{};
        assert.match(fundingText(),/Checking wallet/);
        await refresh();
        assert.equal(hasConnection,false);
        assert.match(connectionWarning(),/access blocked.*local launcher.*unverified/);
        getJSON=async name=>name==='status'?{status:{portfolio:{},run_id:'next'}}:{rows:[]};
        await refresh();
        assert.equal(hasConnection,true);
        assert.equal(statusError,0);
        getJSON=async()=>{throw Error('offline')};
        await refresh();
        assert.equal(hasConnection,false);
        assert.match(connectionWarning(),/Reconnecting.*last available snapshot/);
        assert.doesNotMatch(connectionWarning(),/access blocked/);
        """)

    def test_agent_summary_marks_previous_scan_and_keeps_scanning_distinct(self):
        self.evaluate(QUOTE + r"""
        currentView='workers';
        statusData={run_id:'A',pid:3,phase:'watching',at:now,scans:[row],paper:false,
          portfolio:{risk_mode:'fixed'},limits:{...fixed}};
        supervisor={state:'running',run_id:'A',at:now,worker_pid:3};
        hasConnection=true;
        drawWorkers();
        assert.equal($('teamVotes').textContent,'1 of 1 passed the vote');
        hasConnection=false;
        drawWorkers();
        assert.match($('teamVotes').textContent,/Last scan/);
        assert.match($('teamEvidence').textContent,/Last scan/);
        hasConnection=true;
        statusData.scans=[];statusData.phase='scanning';
        drawWorkers();
        assert.match($('teamVotes').textContent,/Scanning/);
        statusData.feed_outages=1;drawWorkers();
        assert.match($('teamVotes').textContent,/Waiting for fresh data/);
        """)
