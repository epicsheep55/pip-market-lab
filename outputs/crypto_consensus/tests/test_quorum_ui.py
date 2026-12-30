"""Render saved ballots offline. No polling, wallet state or browser required."""
from pathlib import Path
import shutil
import subprocess
import unittest


APP = Path(__file__).resolve().parents[1] / "dashboard" / "web" / "app.js"
NODE = shutil.which("node")
FIXTURE = r"""
const assert=require('node:assert/strict');
const sheet={open:false,showModal(){this.open=true}};
const nodes={sheet,modalBody:{},modalTitle:{}};
const document={querySelectorAll:()=>[],getElementById:key=>nodes[key]};
const fetch=()=>assert.fail('No network in ballot tests');
"""
BALLOT = r"""
const xRole='X_SENTIMENT',tgRole='TG_SCANNER';
function sample(rejected=[],missing=[],watch=false){
  const no=new Set([...rejected,...missing,...(watch?walletRoles:[])]);
  const votes=Object.keys(labels).map(agent=>({
    agent,vote:no.has(agent)?'NO':'YES',confidence:missing.includes(agent)?0:90,reason:'reviewed'
  }));
  const vetoes=vetoRoles.filter(v=>no.has(v));
  const social=[xRole,tgRole].filter(v=>!no.has(v)).length,yes=12-no.size;
  return {symbol:'TEST',mint:'demo',action:'Reviewed',votes,vetoes,yes,at:123,cycle:1,
    source:'live',entered:false,approved:yes>=10&&!vetoes.length,
    x_coverage:!missing.includes(xRole),tg_coverage:!missing.includes(tgRole),
    vote_path:{social_yes:social,other_yes:yes-social,missing_social:missing,
      max_with_social:yes+missing.length,needed:Math.max(0,10-yes),
      vetoed:!!vetoes.length,watches_only:watch}};
}
function render(s){
  const before=JSON.stringify(s);
  voteDetails(s);
  assert.equal(JSON.stringify(s),before);
  const html=nodes.modalBody.innerHTML;
  assert.equal((html.match(/class="quorum"/g)||[]).length,1);
  assert.equal((html.match(/class="voter"/g)||[]).length,12);
  assert.equal(nodes.modalTitle.textContent,'TEST · '+s.yes+'/12 yes');
  return html.split('<section class="quorum">')[1].split('</section>')[0];
}
"""


@unittest.skipUnless(NODE, "Node.js is needed to run the offline dashboard checks")
class QuorumUITests(unittest.TestCase):
    def run_js(self, assertions):
        source, marker, _ = APP.read_text("utf-8").partition("document.addEventListener('click'")
        self.assertTrue(marker, "Stop before browser startup and polling")
        result = subprocess.run(
            [NODE, "-"], input="\n".join([FIXTURE, source, BALLOT, assertions]),
            capture_output=True, encoding="utf-8", timeout=15, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_history_question_counts_real_reviews_once_and_separates_wallet_states(self):
        self.run_js(r"""
        const a={...sample(['DEV_WATCHER','SNIPER_EXEC','WHALE_TRACKER','VOLUME_ANALYST'],[xRole,tgRole]),
                 symbol:'<fake>',dev_coverage:false};
        const b={...sample(['DEV_WATCHER','RUG_GUARD','MACRO_CHIEF','MIGRATION','WHALE_TRACKER'],[xRole,tgRole]),
                 cycle:2,at:126,dev_coverage:false};
        const rows=[a,b,{...a},sample([],[],true),{...sample(),source:'mock'},
                    {...a,at:131,cycle:3,faults:['offline']},{...sample(),cycle:4,vote_path:null}];
        const result=quorumHistory(rows,true);
        assert.equal(result.best.yes,6);
        assert.match(result.reply,/Best of 2 recent wallet-sized reviews/);
        assert.match(result.reply,/&lt;fake&gt; at 6\/12/);
        assert.match(result.reply,/9\/12 ceiling applies only to these reviews/);
        assert.match(quorumHistory(rows,false).reply,/Without an active entry session/);
        assert.match(quorumHistory([],true).reply,/No recent wallet-sized reviews/);
        const yes={...sample([],[xRole,tgRole]),at:142,cycle:10,dev_coverage:true};
        const mixed=quorumHistory([...rows,yes],true);
        assert.match(mixed.reply,/1 passed the vote/);
        assert.doesNotMatch(mixed.reply,/9\/12 ceiling/);
        assert.match(mixed.reply,/all ten other agents must agree/);
        const many=Array.from({length:82},(_,i)=>({...b,cycle:i,at:i+1}));
        assert.match(quorumHistory(many,true).reply,/Best of 80/);
        """)

    def test_quorum_question_shows_shared_route_blocker_and_local_vote_limit(self):
        self.run_js(r"""
        const route=['LIQUIDITY_WARDEN','SNIPER_EXEC','EXIT_MANAGER','MACRO_CHIEF'];
        const row={...sample([...route,'WHALE_TRACKER','DEV_WATCHER'],[xRole,tgRole]),
          dev_coverage:false,dev_status:'extended public creator review paused',
          x_status:'search skipped · no verified two-way quote',tg_status:'Direct opt-ins warming up (10m)'};
        row.votes.forEach(v=>{
          if(route.includes(v.agent))v.reason='entry unsupported intermediate asset';
          if(v.agent==='WHALE_TRACKER')v.reason='Large/tracked buyers 0 (need 3+)';
        });
        const before=JSON.stringify(row);
        const {reply}=quorumHistory([row],true);
        assert.equal(JSON.stringify(row),before);
        assert.match(reply,/Risk Gate veto.*unsupported intermediate token/);
        assert.match(reply,/route check blocked 4 votes/);
        assert.match(reply,/no qualifying large buyers/);
        assert.match(reply,/skipped X.*warming up.*creator check was paused/);
        assert.match(reply,/9\/12 ceiling applies only.*just 7\/12/);
        row.votes.find(v=>v.agent==='EXIT_MANAGER').reason='different';
        assert.match(quorumHistory([row],true).reply,/route check blocked 3 votes/);
        """)

    def test_explanations_are_safe_for_vetoes_nine_votes_and_approval(self):
        self.run_js(r"""
        const nine={...sample(['DEV_WATCHER'],[xRole,tgRole]), dev_coverage:false,
          dev_status:'review limit reached at 999 signatures',tg_status:'No direct opt-ins for this mint',
          x_status:'Search saved · no qualifying gap to 10'};
        const msg=quorumHistory([nine],true).reply;
        assert.match(msg,/Both risk checks passed.*history limit.*1 more YES vote\./);
        assert.doesNotMatch(msg,/saved the search|1 more YES votes/);
        const update=dev_status=>quorumHistory([{...nine,dev_status}],true).reply;
        assert.match(update('review limit reached at 7200 successful transactions'),/history limit/);
        assert.match(update('creator history paging in progress, fresh review needed'),/older transaction pages/);
        assert.match(update('creator history paging paused for the next request window'),/public request limit/);
        const rejected=sample(['MACRO_CHIEF']);
        rejected.votes.find(v=>v.agent==='MACRO_CHIEF').reason='<script>bad()';
        const veto=quorumHistory([rejected],true).reply;
        assert.match(veto,/Risk Gate veto.*&lt;script&gt;/);
        assert.doesNotMatch(veto,/<script>|vote passed/);
        const approved=quorumHistory([sample()],true).reply;
        assert.match(approved,/vote passed.*wallet history/);
        assert.doesNotMatch(approved,/veto|9\/12 ceiling/);
        assert.equal(quorumHistory([{...nine,approved:true}],true).best,undefined);
        """)

    def test_six_yes_and_two_missing_sources_cannot_reach_ten(self):
        self.run_js(r"""
        const s=sample([...vetoRoles,'DEV_WATCHER','MIGRATION'],[xRole,tgRole]);
        s.votes.find(v=>v.agent==='RUG_GUARD').reason='<img src=x> Concentrated top holders';
        s.votes.find(v=>v.agent==='MACRO_CHIEF').reason='Volatility elevated';
        const html=render(s);
        assert.match(html,/4 more YES votes needed for 10/);
        assert.match(html,/Missing evidence for X and Telegram\. If both checks passed.*8\/12.*still 2 short/);
        assert.match(html,/Rug Filter veto.*&lt;img src=x&gt; Concentrated top holders/);
        assert.match(html,/Risk Gate veto.*Volatility elevated/);
        assert.match(html,/Other NO votes · Dev Check, Migration/);
        assert.doesNotMatch(nodes.modalBody.innerHTML,/<img/);
        """)

    def test_observed_no_is_excluded_from_hypothetical_votes(self):
        self.run_js(r"""
        const nine=sample([tgRole,'WHALE_TRACKER'],[xRole]);
        const html=render(nine);
        assert.match(html,/One more YES needed for 10/);
        assert.match(html,/Missing evidence for X\. If that check passed.*10\/12/);
        assert.match(html,/Other NO votes · Smart Money, TG Scanner/);
        assert.doesNotMatch(html,/11\/12|threshold met|Watch only/);
        const observed=sample([xRole,tgRole,'MIGRATION']);
        assert.doesNotMatch(render(observed),/Missing evidence for|would reach/);
        observed.x_coverage=false; // Partial evidence with a nonzero confidence.
        assert.doesNotMatch(render(observed),/Missing evidence for|would reach/);
        """)

    def test_historical_wallet_status_and_veto_stay_separate(self):
        self.run_js(r"""
        statusData={portfolio:{authorized:true,armed:true}};
        const watch=render(sample([],[tgRole],true));
        assert.match(watch,/Watch only at review.*No verified wallet session.*9\/12/);
        assert.match(watch,/Missing evidence for Telegram.*9\/12.*still 1 short/);
        assert.doesNotMatch(watch,/veto|threshold met/);
        statusData={};
        const blocked=render(sample(['RUG_GUARD','MIGRATION']));
        assert.match(blocked,/10-vote threshold met.*Rug Filter veto.*veto blocks entry/);
        assert.doesNotMatch(blocked,/Watch only|Both risk checks passed/);
        const enough=render(sample());
        assert.match(enough,/Both risk checks passed.*cannot confirm a swap/);
        assert.doesNotMatch(enough,/Watch only|needed for 10|veto/);
        """)

    def test_all_votes_and_missing_social_combinations(self):
        self.run_js(r"""
        let total=0;
        const roles=Object.keys(labels);
        for(let ballot=0;ballot<4096;ballot++){
          const rejected=roles.filter((_,index)=>ballot&(1<<index));
          for(const gaps of [[],[xRole],[tgRole],[xRole,tgRole]]){
            if(!gaps.every(agent=>rejected.includes(agent)))continue;
            const html=quorumExplanation(sample(rejected,gaps));
            assert.ok(html);
            assert.equal(html.includes('threshold met'),rejected.length<=2);
            assert.equal(html.includes('quorumVeto'),rejected.some(name=>vetoRoles.includes(name)));
            const max=html.match(/would reach <b>(\d+)\/12/);
            const expected=gaps.length&&rejected.length>2?12-rejected.length+gaps.length:null;
            assert.equal(max?Number(max[1]):null,expected);
            total++;
          }
        }
        assert.equal(total,9216);
        """)

    def test_unknown_inconsistent_and_legacy_rows_keep_original_ballot(self):
        self.run_js(r"""
        for(const edit of [
          s=>delete s.vote_path,s=>s.legacy_roles=true,s=>s.votes.pop(),s=>s.faults=['offline'],
          s=>s.vote_path.max_with_social=11,s=>s.vote_path.needed='1',s=>s.vote_path.social_yes=2,
          s=>s.vote_path.missing_social=[xRole,xRole],s=>s.vote_path.missing_social=['<script>'],
          s=>s.vote_path.vetoed=true,s=>s.vote_path.watches_only=true,s=>s.x_coverage=null,
          s=>s.votes.find(v=>v.agent===xRole).confidence=50
        ]){
          const row=sample(['DEV_WATCHER','MIGRATION'],[xRole]);
          edit(row);
          voteDetails(row);
          assert.doesNotMatch(nodes.modalBody.innerHTML,/class="quorum"|<script>/);
          assert.match(nodes.modalBody.innerHTML,/Full ballot/);
          assert.match(nodes.modalBody.innerHTML,row.legacy_roles?/earlier ballot/:/entry needs ten YES/);
        }
        """)

    def test_saved_search_is_distinct_from_missing_quote_or_credit(self):
        self.run_js(r"""
        const saved={x_coverage:false,x_status:'Search saved · no qualifying gap to 10'};
        const taken={x_coverage:false,x_status:'Search saved · another candidate got this scan’s slot'};
        const paused={x_coverage:false,x_status:'Insufficient free credits for a search'};
        const size={x_coverage:false,x_status:'Search saved · waiting for a verified wallet size'};
        const limit={x_coverage:false,x_status:'insufficient room for a 15-post sample today'};
        const hint=rows=>evidenceHint(sourceReview(inputFor(xRole),rows),rows);
        assert.match(hint([saved]),/No qualifying gap/);
        assert.match(hint([taken]),/Another token/);
        assert.match(hint([saved,taken]),/Search saved/);
        assert.match(hint([paused]),/Free search paused/);
        assert.match(hint([size]),/Waiting for wallet size/);
        assert.match(hint([limit]),/Free search paused/);
        """)
