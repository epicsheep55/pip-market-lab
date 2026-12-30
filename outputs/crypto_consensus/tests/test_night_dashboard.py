"""Run the shipped JavaScript with synthetic votes and controllable clocks. No browser or network."""
from pathlib import Path
import json
import shutil
import subprocess
import unittest

from tests.test_decision_review import DATA, DOM

NODE = shutil.which("node")
WEB = Path(__file__).resolve().parents[1] / "dashboard" / "web"
START = r"""
const assert=require('node:assert/strict');
const nodes={};
const document={getElementById(id){
  return nodes[id]??={textContent:'',innerHTML:'',classList:{toggle(){}},dataset:{},setAttribute(){},style:{}};
}, querySelectorAll(){return []}, activeElement:null};
const window={document};
const now=1800000000;
Date.now=()=>now*1000;
"""
POLL = r"""
const calls=[], frames=[];
let value={run_id:'A',at:now,cycle:1,phase:'watching',portfolio:{armed:false,pending:false,history:[]}};
const envelope=()=>({status:structuredClone(value),supervisor:{state:'running',at:now}});
refreshAccount=()=>frames.push([book().pending,book().armed]);
updateHealth=()=>{};
drawChart=()=>{};
const defer=()=>{let resolve,reject;const p=new Promise((r,f)=>{resolve=r;reject=f});return {p,resolve,reject}};
const wait=()=>new Promise(r=>setImmediate(r));
"""


@unittest.skipUnless(NODE, "Node is optional for offline dashboard checks")
class NightDashboard(unittest.TestCase):
    def node(self, script):
        result = subprocess.run([NODE, "-"], input=script, capture_output=True, encoding="utf8", timeout=12)
        self.assertEqual(result.returncode, 0, result.stderr[-1800:])

    def evaluate(self, js):
        code = (WEB / "app.js").read_text("utf8").split("document.addEventListener('click'")[0]
        self.node(START + code + "\n;(async()=>{\n" + js + "\n})().catch(e=>{console.error(e);process.exitCode=1});")

    def reviews(self, js):
        js_source = json.dumps((WEB / "decision_review.js").read_text("utf8"))
        self.node(DOM + "\nrequire('node:vm').runInNewContext(" + js_source + ",{window,document,Date});\n" + DATA + r"""
          const show=(scans,overrides={})=>window.pipBoardReviews({
            connected:true, mode:'live', paper:false,phase:'watching',armed:true,riskVerified:true,
            cycle:14, at:now, interval:30, scans, portfolio:{...active}, ...overrides});
        """ + js)

    def test_real_pass_has_priority_over_eleven_yes_and_a_veto(self):
        self.reviews("""
          const a=ballot([rug]),b=ballot(social,{mint:'B'.repeat(32)});
          const v=show([a,b]);assert.equal(v.length,2);
          assert.equal(v[0].row,b);assert.equal(v[0].row.yes,10);
          assert.equal(v[1].row.approved,false);
          assert.match(v[1].reasons[0],/Rug Filter veto/i);
        """)

    def test_invalid_batch_or_votes_do_not_reuse_prior_answers(self):
        self.reviews("""
          const x=ballot();assert.equal(show([x]).length,1);
          for(const override of [{connected:false},{at:now-200},{feed_outages:1},{phase:'stopped'},
                                  {paper:true},{riskVerified:false},{cycle:15}]){
            assert.equal(show([x],override).length,0);
          }
          for(const change of [{yes:9},{vote_path:null},{faults:['lost']},{source:'demo'},
                                {votes:x.votes.slice(1)},{approved:false},{entered:true}]){
            assert.equal(show([{...x,...change}]).length,0);
          }
          assert.equal(show([x,{...x}]).length,0);
          assert.equal(show([x],{phase:'scanning'}).length,1);
        """)

    def test_wallet_vote_absence_limits_watch_only(self):
        self.reviews("""
          const good=ballot(['POSITION_SIZER','SNIPER_EXEC','EXIT_MANAGER']);
          good.vote_path.watches_only=true;
          assert.equal(show([good])[0].watch,true);
          const bad=ballot(['SNIPER_EXEC','EXIT_MANAGER']);
          bad.vote_path.watches_only=true;
          assert.equal(show([bad]).length,0);
        """)

    def test_pending_wallet_status_preempts_delayed_charts_and_decisions(self):
        self.evaluate(POLL + """
          const prices=defer(), votes=defer();
          getJSON=async name=>{
            calls.push(name);return name==='status'?envelope():name==='market'?prices.p:votes.p;
          };
          await refresh();
          value.portfolio.pending=true;await refresh();
          assert.deepEqual(frames,[[false,false],[true,false]]);
          assert.deepEqual(calls,['status','market','decisions','status']);
          assert.equal(pending,false);
          prices.resolve({charts:{}});votes.resolve({rows:[]});await wait();await refresh();
          assert.deepEqual(calls.slice(4),['status']);
        """)

    def test_a_late_reply_from_an_older_batch_cannot_overwrite_newer_data(self):
        self.evaluate(POLL + """
          const old=defer();
          getJSON=async name=>name==='status'?envelope():value.cycle===1?old.p:
             name==='market'?{source:'new'}:{rows:[{symbol:'new'}]};
          await refresh();value.cycle++;await refresh();await wait();
          old.resolve({source:'old',rows:[{symbol:'old'}]});await wait();
          assert.equal(market.source,'new');assert.equal(historyRows[0].symbol,'new');
          assert.equal(historyAlert,'');
        """)

    def test_only_failed_stream_retries_and_history_survives_missing_chart(self):
        self.evaluate(POLL + """
          getJSON=async name=>{
            calls.push(name);
            if(name==='status')return envelope();
            if(name==='decisions')return {rows:[{symbol:'recorded'}]};
            if(calls.filter(n=>n==='market').length<2)throw Error('late');
            return {source:'fresh'};
          };
          await refresh();await wait();
          assert.match(historyAlert,/Chart unavailable/);assert.equal(historyRows.length,1);
          await refresh();await wait();assert.deepEqual(calls.slice(3),['status','market']);
          assert.equal(market.source,'fresh');assert.equal(historyAlert,'');
        """)

    def test_restart_discards_history_even_when_new_feeds_are_delayed(self):
        self.evaluate(POLL + """
          const later=defer();
          getJSON=async name=>name==='status'?envelope():value.run_id==='A'?
            (name==='market'?{source:'old'}:{rows:[{}]}):later.p;
          await refresh();await wait();assert.equal(historyRows.length,1);
          picked='previous';savedPasses=[{}];value.run_id='B';await refresh();
          assert.deepEqual(market,{});assert.deepEqual(historyRows,[]);
          assert.equal(picked,'');assert.equal(savedPasses.length,0);
          later.resolve({rows:[]});await wait();
        """)

    def test_question_matches_saved_score_mint_and_symbol_without_substrings(self):
        self.evaluate("""
          const t={source:'live',symbol:'TAPP',yes:11,mint:'A'.repeat(38),at:1};
          const rows=[{...t,at:2,yes:10},{...t,symbol:'TAPPS',at:3},t];
          assert.equal(reviewLookup("Why didn't we buy TAPP at 11/12?",rows).row,t);
          assert.equal(reviewLookup("What happened to $TAPP?",rows).row.yes,10);
          assert.match(reviewLookup("Why buy TAPE?",rows).error,/couldn/);
          assert.match(reviewLookup("Votes for TAPP",[...rows,{...t,mint:'B'.repeat(38)}]).error,/mint/);
          assert.equal(reviewLookup("review "+t.mint,[t]).row,t);
          assert.equal(reviewLookup("Please buy $TAPP",[t]).row,undefined);
        """)

    def test_same_symbol_different_mint_needs_a_unique_record(self):
        self.evaluate("""
          const pass={source:'live',symbol:'TAPP',yes:11,mint:'A'.repeat(40),at:1,cycle:3,approved:true};
          const other={...pass,at:2,mint:'B'.repeat(40),yes:2,approved:false};
          const sets=[pass,other];
          assert.match(reviewLookup("Why didn't we buy TAPP?",sets).error,/mint/);
          const exact=reviewLookup("Why didn't we buy TAPP at 11/12?",sets);
          assert.equal(exact.row,pass);assert.equal(exact.multiple,true);
          assert.equal(reviewLookup("What happened to $TAPP 11 out of 12?",sets).row,pass);
          const ambiguous=reviewLookup("Why buy TAPP 11/12?",[pass,pass,{...other,yes:11}]);
          assert.equal(ambiguous.row,undefined);assert.equal(ambiguous.choices.length,2);
          assert.match(reviewChoices(ambiguous.choices),/AAAAAA…AAAAAA/);
          assert.match(reviewChoices(ambiguous.choices),/BBBBBB…BBBBBB/);
        """)

    def test_default_search_includes_saved_passes_once_and_respects_case_of_mint(self):
        self.evaluate("""
          const review={source:'live',symbol:'TAPP',yes:11,mint:'A'.repeat(40),at:now,cycle:3,
            approved:true,entered:false,vetoes:[],votes:[],price:.0001};
          const older={...review,mint:'a'.repeat(40),at:now-10,cycle:2};
          savedPasses=[{...review,archived:true},{...older,archived:true}];historyRows=[review];
          $('filter').value='all';$('search').value='TAPP';showHistory();
          assert.equal(($('ledger').innerHTML.match(/data-scan=/g)||[]).length,2);
          $('search').value=review.mint;showHistory();
          assert.equal(($('ledger').innerHTML.match(/data-scan=/g)||[]).length,1);
          assert.ok($('ledger').innerHTML.includes(review.mint));
        """)

    def test_block_display_is_token_specific_time_bounded_and_escaped(self):
        self.evaluate("""
          const r={source:'live',symbol:'P',at:now-11,cycle:10,roster:'strategy',mint:'M',approved:true,entered:false};
          const entry_block={title:'<img>',detail:'Out of date',at:now-8};
          savedPasses=[{...r,entry_block}];
          assert.match(historicalNotice(r),/&lt;img&gt;/);
          for(const change of [{mint:'D'},{at:now},{cycle:11},{roster:'earlier'},{entered:true},{approved:false}]){
            assert.equal(historicalNotice({...r,...change}),'');
          }
          savedPasses.push({...r,entry_block});assert.equal(historicalNotice(r),'');
        """)

    def test_pending_or_offline_wallet_removes_last_block_note(self):
        self.evaluate("""
          const common={mode:'live',paper:false,at:now,phase:'watching',interval:30,run_id:'B',pid:14,
            execution_note:{at:now-3,title:'Price expired',detail:'Too old'}};
          supervisor={run_id:'B',worker_pid:14,state:'running',at:now};
          statusData={...common,portfolio:{pending:false}};hasConnection=true;
          updateDeskStatus();assert.equal($('lastBlock').hidden,false);
          statusData.portfolio.pending=true;updateDeskStatus();
          assert.equal($('lastBlock').hidden,true);assert.equal($('blockTitle').textContent,'');
          statusData.portfolio.pending=false;hasConnection=false;updateDeskStatus();
          assert.equal($('lastBlock').hidden,true);
        """)

    def test_replay_is_never_rewritten_as_reason_or_confirmed_purchase(self):
        self.evaluate("""
          const row={source:'live',symbol:'SAVED',mint:'M',at:now-8,cycle:7,approved:true,entered:false,yes:11};
          const cost_replay={rate:.9998,gap_pct:5.0169147,exceeds:true,debit_usd:.42,net_usd:.398928958,fees_usd:.0062};
          savedPasses=[{...row,cost_replay}];
          const text=compactReason(row);
          assert.match(text,/5.017%/);assert.match(text,/No wallet reason is linked/);
          assert.match(historicalNotice(row),/Saved quote recheck/);
          assert.doesNotMatch(historicalNotice(row),/No order was sent/);
          assert.equal(historicalNotice({...row,cycle:6}),'');
          savedPasses[0].cost_replay.exceeds=null;
          assert.equal(historicalNotice(row),'');
        """)
