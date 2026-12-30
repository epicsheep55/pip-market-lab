"""Exercise the shipped decision card with synthetic ballots and an in-memory DOM."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "dashboard" / "web" / "decision_review.js"
NODE = shutil.which("node")
DOM = r"""
const assert = require('node:assert/strict');
const now = 1800000000;
Date.now = () => now * 1000;
let writes = 0;
class Element {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.attributes = {};
    this.className = this.text = '';
    this.open = this.hidden = false;
  }
  appendChild(node) { this.children.push(node); return node; }
  setAttribute(name,value) { this.attributes[name] = String(value); }
  set className(value) { writes++; this._className = value; }
  get className() { return this._className; }
  set hidden(value) { writes++; this._hidden = value; }
  get hidden() { return this._hidden; }
  set textContent(value) { writes++; this.children = []; this.text = String(value); }
  get textContent() { return this.text + this.children.map(c => c.textContent).join(''); }
  set innerHTML(value) { assert.fail('The decision card must use text nodes'); }
  focus() { document.activeElement = this; }
}
const document = {createElement: tag => new Element(tag), activeElement:null};
const window = {document};
const root = document.createElement('section');
function find(name, node=root) {
  return [node, ...node.children.flatMap(c => find(name,c))].filter(
    e => e.className.split(/\s+/).includes(name));
}
function one(name) {
  const matches = find('dr-' + name);
  assert.equal(matches.length, 1, name);
  return matches[0];
}
function visible(node) {
  return node.hidden ? '' : [node.text, ...node.children.map(visible)].join(' ').trim();
}
const text = name => visible(one(name));
"""

DATA = r"""
const rug = 'RUG_GUARD', gate = 'MACRO_CHIEF';
const roles = ['WHALE_TRACKER','DEV_WATCHER',rug,'X_SENTIMENT','VOLUME_ANALYST',
               'LIQUIDITY_WARDEN','TG_SCANNER','MIGRATION','POSITION_SIZER',
               'SNIPER_EXEC','EXIT_MANAGER',gate];
const social = ['X_SENTIMENT','TG_SCANNER'];
const active = {authorized:true, armed:true, funded:true, wallet:'On file', connected:true,
  as_of:now, pending:false, risk_mode:'fixed', equity:9.5, halt_until:0, stale:[]};
const summary = {reviews:23, scans:12, distinct_mints:13, complete:20, both_vetoes_passed:11,
  approved:3, top_yes:12, smart_money:8, volume_flow:10, both_flow:5, dev_check:15,
  telegram:9, roundtrips:11, wallet_sized:14, start:now-800, end:now-2};
function ballot(no=[], overrides={}) {
  const votes = roles.map(agent => ({agent, vote:no.includes(agent)?'NO':'YES',
    confidence:90, reason:'Checked'}));
  const vetoes = [rug,gate].filter(a => no.includes(a));
  const yes = 12 - no.length;
  const socialYes = social.filter(a => !no.includes(a)).length;
  const vote_path = {other_yes:yes-socialYes, social_yes:socialYes, missing_social:[],
    max_with_social:yes, needed:Math.max(0,10-yes), vetoed:!!vetoes.length, watches_only:false};
  return {source:'live', at:now-2, cycle:14, symbol:'TEST', mint:'A'.repeat(32),
    vote_path, x_coverage:true, tg_coverage:true,
    votes, yes, vetoes, faults:[], approved:yes>=10 && !vetoes.length, entered:false, ...overrides};
}
function render(scans, changes={}) {
  const status = {connected:true, mode:'live', paper:false, phase:'watching', armed:true, riskVerified:true,
    cycle:14, at:now, interval:60, scans, portfolio:{...active},
    walletMode:'Automatic swaps', entryStatus:'Ready for review',
    ...changes};
  const original = JSON.stringify(status);
  window.pipDecisionReview(root,status);
  assert.equal(JSON.stringify(status), original, 'Rendering changed a recorded review');
}
"""


@unittest.skipUnless(NODE, "Node.js is optional for offline dashboard tests")
class DecisionReviewTests(unittest.TestCase):
    def run_js(self, assertions):
        script = json.dumps(SCRIPT.read_text(encoding="utf-8"))
        load = "require('node:vm').runInNewContext(" + script + ", {window, document, Date});"
        result = subprocess.run(
            [NODE, "-"], input="\n".join((DOM, load, DATA, assertions)),
            capture_output=True, encoding="utf-8", timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_ten_yes_votes_do_not_override_either_veto(self):
        self.run_js(r"""
        for (const no of [[rug,gate], [rug,'MIGRATION'], [gate,'DEV_WATCHER']]) {
          const row = ballot(no);
          render([row]);
          assert.equal(text('score'), '10/12 YES');
          assert.equal(find('dr-veto').length, 2);
          assert.equal(find('dr-fail').length, row.vetoes.length);
          assert.equal(find('dr-pass').length, 2 - row.vetoes.length);
          for (const role of row.vetoes) {
            const label = role === rug ? 'Rug Filter' : 'Risk Gate';
            assert.ok(find('dr-fail').some(e => visible(e).includes(label) && /NO/.test(visible(e))));
          }
          assert.doesNotMatch(text('status'), /approved|vote passed/i);
        }
        const passed = ballot(social, {symbol:'PASS', mint:'B'.repeat(32)});
        render([passed,ballot([gate])]);
        assert.equal(text('score'), '11/12 YES');
        assert.match(text('status'), /veto/i);
        assert.match(text('next'), /different candidate passed/i);
        """)

    def test_only_consistent_current_live_ballots_can_win(self):
        self.run_js(r"""
        const valid = ballot([...social,'MIGRATION']);
        const newer = {...valid, symbol:'NEW', at:now-1, mint:'B'.repeat(32)};
        for (const edit of [
          s => s.source='mock', s => s.legacy_roles=true, s => s.cycle--, s => s.entered=true,
          s => s.at=now-600, s => s.at=now+1, s => s.mint='A'.repeat(129),
          s => delete s.vote_path, s => s.vote_path.watches_only=true,
          s => s.vote_path.max_with_social=10, s => s.vote_path.social_yes=1,
          s => s.vote_path.needed=1, s => s.vote_path.vetoed=true,
          s => s.faults=['timeout'], s => s.yes=11, s => s.approved=false,
          s => s.vetoes=[rug], s => s.votes.pop(), s => s.votes[0].agent='SCOUT',
          s => s.votes[0].agent=s.votes[1].agent, s => s.votes[0].confidence=101
        ]) {
          const invalid = ballot([], {symbol:'INVALID'});
          edit(invalid);
          render([invalid,valid,newer]);
          assert.equal(text('score'), '9/12 YES');
          assert.match(text('candidate'), /NEW/);
          assert.match(text('next'), /1 more YES vote needed for 10/i);
          render([invalid]);
          assert.equal(text('score'), '—');
        }
        """)

    def test_reason_limit_counts_unicode_code_points_like_python(self):
        self.run_js(r"""
        const row = ballot([rug]);
        const vote = row.votes.find(v => v.agent === rug);
        for (const reason of ['ok '.repeat(170)+'🚀🚀', '🚀'.repeat(512)]) {
          assert.equal(Array.from(reason).length, 512);
          vote.reason = reason;
          render([row]);
          assert.equal(text('score'), '11/12 YES');
          assert.equal(find('dr-fail').length, 1);
          vote.reason += '!';
          render([row]);
          assert.equal(text('score'), '—');
          assert.equal(find('dr-fail').length, 0);
        }
        """)

    def test_missing_evidence_and_observed_risk_can_coexist(self):
        self.run_js(r"""
        function explain(agent, confidence, reason) {
          const row = ballot([agent]);
          Object.assign(row.votes.find(v => v.agent === agent), {confidence,reason});
          render([row]);
          assert.equal(find('dr-fail').length, 1);
          return text('reasons');
        }
        assert.match(explain(gate,100,'Entry quote expired or missing'), /Unresolved.*quote/i);
        assert.match(explain(gate,100,'exit unsupported SOL bridge · Impact 1.01% exceeds the 1% cap'),
                     /Risk · Price impact above the cap/i);
        assert.match(explain(gate,100,'entry route misses audited pool'), /Risk · .*audited pool/i);
        assert.match(explain(gate,100,'Jupiter estimate · Impact 1.0002% exceeds the 1% cap on entry · exit quote skipped'),
                     /Buy impact 1\.0002% exceeds 1% · sell quote skipped/);
        assert.match(explain(gate,100,'Jupiter estimate · Impact 1.19% exceeds the 1% cap on exit'),
                     /Sell impact 1\.19% exceeds 1%/);
        assert.match(explain(gate,100,'entry unsupported SOL bridge'), /Unsupported SOL bridge on the buy/);
        assert.match(explain(gate,100,'exit unsupported intermediate asset'), /Unexpected token on the sell route/);
        assert.match(explain(gate,100,'entry unsupported or inconsistent route preview'), /No verified Jupiter buy route/);
        assert.doesNotMatch(explain(gate,100,'exit unsupported SOL bridge with private data'), /private data/);
        assert.match(explain(rug,98,'no recent attributable sale in this pool'), /Unresolved.*sale/i);
        assert.match(explain(gate,90,'24h BTC -6.0% SOL +1.0% range 4.0%'), /Risk.*BTC/i);
        assert.match(explain(gate,100,'Order outside current account limits'), /Account limit/i);
        assert.match(explain(gate,100,'Migration check failed · PumpSwap buys or sells paused'),
                     /Risk · .*paused/i);
        assert.match(explain(gate,100,'Migration check failed · Migration mint, pool or venue mismatch'),
                     /Risk · .*mismatch/i);
        assert.match(explain(gate,100,'Migration check failed · Migration check expired'),
                     /Unresolved.*migration/i);
        assert.match(explain(rug,0,'Authorities off | Grok 7/10, price=1'), /Risk · Grok/i);
        assert.match(explain(rug,0,'Authorities off | Grok review unavailable'), /Unresolved.*Grok/i);
        const review = explain(rug,0,'Authorities off | Grok 7/10, price=1, top10_pct=26, data gaps');
        assert.match(review, /Risk · Grok/i);
        assert.match(review, /Unresolved.*Grok/i);
        assert.doesNotMatch(review, /price=|top10_pct=/);
        const adverse = explain(rug,98,'mint authority on');
        assert.match(adverse, /Risk.*mint authority/i);
        assert.doesNotMatch(adverse, /Unresolved/i);
        const mixed = explain(rug,0,'missing/stale audit, mint authority on, deployer risk observed');
        assert.match(mixed, /Risk.*mint authority.*creator/i);
        assert.match(mixed, /Unresolved.*audit/i);
        """)

    def test_volume_and_social_measurements_are_distinct_from_unavailable_samples(self):
        self.run_js(r"""
        const row = ballot([...social,'VOLUME_ANALYST']);
        const [x,tg] = social.map(name => row.votes.find(v => v.agent === name));
        const volume = row.votes.find(v => v.agent === 'VOLUME_ANALYST');
        volume.reason = '9 wallets (need 10+) · Volume 1.7x median (1.5x+)';
        volume.confidence = 70;
        x.reason = tg.reason = '6 independent authors, +20% activity, 0% suspect';
        x.confidence = tg.confidence = 60;
        render([row]);
        assert.match(text('reasons'), /fewer than 10 wallets/i);
        assert.match(text('reasons'), /X Sentiment.*activity or author checks failed/i);
        assert.doesNotMatch(text('reasons'), /no verified (X|Telegram) sample/i);
        volume.reason = 'Cannot verify fresh wallet sample';
        x.reason = tg.reason = 'Incomplete or expired post evidence';
        volume.confidence = x.confidence = tg.confidence = 0;
        row.x_coverage = row.tg_coverage = false;
        Object.assign(row.vote_path, {missing_social:social,max_with_social:11});
        render([row]);
        assert.equal(text('score'), '9/12 YES');
        assert.doesNotMatch(text('reasons'), /fewer than 10 wallets|activity or author checks failed/i);
        assert.match(text('reasons'), /Volume Flow.*unverified/i);
        assert.match(text('reasons'), /no verified X sample/i);
        assert.match(text('reasons'), /no verified Telegram sample/i);
        """)

    def test_deferred_quote_does_not_imply_a_failed_route_request(self):
        self.run_js(r"""
        const row = ballot([gate,'WHALE_TRACKER','DEV_WATCHER','VOLUME_ANALYST']);
        const risk = row.votes.find(v => v.agent === gate);
        risk.reason = 'Quote deferred · Smart Money, Dev Check and Volume Flow cannot pass';
        render([row]);
        assert.equal(text('score'), '8/12 YES');
        assert.match(text('reasons'), /quote deferred.*no route was requested/i);
        assert.match(text('reasons'), /Smart Money.*Dev Check.*Volume Flow.*at most 9 YES/i);
        assert.doesNotMatch(text('reasons'), /quote expired|route or cost unverified/i);
        risk.reason = 'Quote deferred · at least three independent checks cannot pass';
        render([row]);
        assert.match(text('reasons'), /no route was requested.*at least three.*at most 9 YES/i);
        assert.doesNotMatch(text('reasons'), /route or cost unverified/i);
        risk.reason = 'entry quote timed out';
        render([row]);
        assert.match(text('reasons'), /Unresolved.*route or cost unverified/i);
        assert.doesNotMatch(text('reasons'), /quote deferred|no route was requested/i);
        """)

    def test_unhealthy_voters_leave_the_recorded_tally_visible(self):
        self.run_js(r"""
        const rows = [ballot(social)];
        render(rows, {votersReady:false});
        assert.equal(text('score'), '10/12 YES');
        assert.match(text('status'), /recorded vote only.*waiting for 12 healthy voters/i);
        render(rows, {votersReady:true});
        assert.equal(text('score'), '10/12 YES');
        assert.doesNotMatch(text('status'), /waiting for 12 healthy voters/i);
        """)

    def test_vote_approval_is_separate_from_wallet_and_execution(self):
        self.run_js(r"""
        const row = ballot(social);
        render([row]);
        assert.equal(text('score'), '10/12 YES');
        assert.equal(find('dr-pass').length, 2);
        assert.match(text('status'), /vote passed/i);
        assert.match(text('next'), /cannot confirm.*history/i);
        for (const [portfolio, walletMode, entryStatus, wording] of [
          [{authorized:false}, 'Watch only', 'Swaps off', /watch only.*swaps off/i],
          [{pending:true}, 'Auto · waiting', 'Receipt pending', /receipt pending/i],
          [{pending:true,as_of:now-31}, 'Verify wallet', 'Checking access', /receipt pending.*wallet unverified/i],
          [{halt_until:now+300}, 'Paused', 'Entries paused', /entries paused/i],
          [{halt_until:now+300,protective_stops_active:true}, 'Stops only', 'Entries paused', /stops only/i]
        ]) {
          render([row], {armed:false, walletMode, entryStatus, portfolio:{...active,armed:false,...portfolio}});
          assert.match(text('status'), wording);
          assert.doesNotMatch(visible(root), /bought|confirmed purchase|order placed/i);
        }
        render([row], {entryStatus:'Entries waiting'});
        assert.match(text('status'), /waiting/i);
        const watch = ballot(['POSITION_SIZER','SNIPER_EXEC','EXIT_MANAGER']);
        watch.vote_path.watches_only = true;
        render([watch]);
        assert.equal(text('score'), '9/12 YES');
        assert.match(text('reasons'), /watch only at review/i);
        assert.match(text('next'), /9\/12.*new verified wallet review.*both risk checks/i);
        assert.doesNotMatch(text('next'), /1 more YES/i);
        """)

    def test_optional_summary_and_keyboard_focus_survive_refreshes(self):
        self.run_js(r"""
        const rows = [ballot([rug])];
        root.hidden = true;  // Initial markup, and the app's fallback after a failed refresh.
        render(rows);
        assert.equal(root.hidden, false);
        assert.equal(root.tabIndex, 0);
        assert.ok(one('title').id);
        assert.equal(root.attributes['aria-labelledby'], one('title').id);
        const details = one('details'), toggle = one('summary');
        assert.equal(details.tagName, 'DETAILS');
        assert.equal(details.children[0], toggle);
        assert.equal(toggle.tagName, 'SUMMARY');
        assert.ok(text('summary'));
        assert.ok(text('note'));
        assert.equal(text('metrics'), '');
        root.hidden = true;
        render(rows);
        assert.equal(root.hidden, false);
        toggle.focus();
        details.open = true;
        render(rows, {review_summary:summary});
        writes = 0;
        render(rows, {review_summary:summary});
        assert.equal(writes, 0, 'An identical poll rewrote text, classes or visibility');
        assert.equal(one('details'), details);
        assert.equal(one('summary'), document.activeElement);
        assert.equal(details.open, true);
        const metrics = Object.fromEntries(find('dr-metric').map(row => row.children.map(visible)));
        assert.equal(metrics['Reviews'], '23');
        assert.equal(metrics['Highest YES tally'], '12/12');
        assert.equal(metrics['Both risk checks passed'], '11');
        assert.equal(metrics['Vote approvals'], '3');
        assert.equal(metrics['Size Calc YES with wallet'], '14');
        assert.equal(text('score'), '11/12 YES', 'Historical peak replaced the current tally');
        const label = 'Both flow and both risk checks YES';
        assert.equal(metrics[label] || '', '');
        render(rows, {review_summary:{...summary, both_flow_clear:2}});
        assert.match(text('note'), /both voted YES on 5 reviews.*2 cleared both risk checks/);
        assert.equal(Object.fromEntries(find('dr-metric').map(row => row.children.map(visible)))[label], '2');
        for (const invalid of [{...summary, approved:99}, {...summary, both_flow:9},
                               {...summary, both_flow_clear:6}, {...summary, both_flow_clear:false},
                               {...summary, both_flow_clear:0},
                               {...summary, end:now+1}, null, undefined]) {
          render(rows, {review_summary:summary});
          render(rows, {review_summary:invalid});
          assert.ok(text('note'));
          assert.equal(text('metrics'), '');
          assert.ok(find('dr-metric').every(row => row.children[1].textContent === ''));
          assert.equal(one('summary'), toggle);
          assert.equal(one('details').open, true);
        }
        details.open = false;
        render(rows, {review_summary:summary});
        assert.equal(one('details').open, false);
        assert.equal(one('summary'), document.activeElement);
        """)

    def test_stale_disconnected_and_empty_updates_clear_previous_votes(self):
        self.run_js(r"""
        const current = [ballot()];
        for (const changes of [{at:now-600}, {connected:false}, {scans:[]}, {riskVerified:false},
                               {phase:'scanning'}, {paper:true}, {phase:'stopped'}]) {
          render(current);
          assert.equal(text('score'), '12/12 YES');
          render(current,changes);
          assert.equal(text('score'), '—');
          assert.doesNotMatch(text('candidate'), /TEST/);
          assert.equal(find('dr-pass').length, 0);
          assert.ok(text('status'));
        }
        for (const age of [125,126,-5,-6]) {
          render([ballot([], {at:now-age})], {at:now-age});
          assert.equal(text('score'), age<=125 && age>=-5 ? '12/12 YES' : '—');
        }
        render([ballot([], {at:now+2})], {interval:0,at:now+2});
        assert.equal(text('score'), '—');
        for (const changes of [{connected:false}, {phase:'scanning',at:now-126}]) {
          render(current, {review_summary:summary,phase:'scanning'});
          assert.equal(text('score'), '—');
          assert.match(text('metrics'), /\b23\b/);
          render(current, {review_summary:{...summary,end:now-130}, ...changes});
          assert.equal(text('metrics'), '');
        }
        """)

    def test_untrusted_fields_never_become_markup_or_raw_diagnostics(self):
        self.run_js(r"""
        const injection = '<svg onload="alert(1)">@private';
        const row = ballot([rug], {symbol:'<img src=x>', action:injection, dev_status:injection});
        row.votes.find(v => v.agent === rug).reason = injection;
        render([row]);
        assert.equal(text('score'), '11/12 YES');
        assert.doesNotMatch(root.textContent, /@private|<img|<svg|onload/);
        """)
