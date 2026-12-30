"""Exercise the shipped chat code against synthetic, in-memory browser data."""
from pathlib import Path
import shutil
import subprocess
import unittest


APP = Path(__file__).resolve().parents[1] / "dashboard" / "web" / "app.js"
NODE = shutil.which("node")
HARNESS = r"""
const assert=require('node:assert/strict');
const elements=new Map();
const element=()=>({
  children:[], innerHTML:'', scrollHeight:0, scrollTop:0, clientHeight:400,
  appendChild(child){this.children.push(child)},
  get lastElementChild(){return this.children.at(-1)},
  contains(x){return x===this}
});
const document={
  querySelectorAll(){return []}, createElement:element, activeElement:null,
  getElementById(id){if(!elements.has(id))elements.set(id,element());return elements.get(id)}
};
let now=1800000000;
Date.now=()=>now*1000;
"""

DATA = r"""
const mint='A'.repeat(32), other='B'.repeat(32);
const row=(cycle,yes=3,reason='Exit unsupported',overrides={})=>{
  const roles=Object.keys(labels).filter(a=>a!=='RUG_GUARD'&&a!=='MACRO_CHIEF');
  const voters=['RUG_GUARD',...roles].slice(0,yes);
  return {cycle,at:1800000000+cycle*60,yes,mint,symbol:'TEST',approved:false,entered:false,
    source:'live',action:'Veto',faults:[],vetoes:['MACRO_CHIEF'],
    votes:Object.keys(labels).map(agent=>({agent,confidence:80,
      reason:agent==='MACRO_CHIEF'?reason:'Observed',
      vote:voters.includes(agent)?'YES':'NO'})),...overrides};
};
const show=(rows,past=[],changes={})=>{
  const r=rows[0];
  now=r.at;
  hasConnection=true;
  supervisor={state:'running',at:now,worker_pid:5,run_id:'one'};
  statusData={run_id:'one',pid:5,cycle:r.cycle,at:now,scans:rows,
    paper:false,phase:'watching',interval:60,limits:{...fixed},
    portfolio:{risk_mode:'fixed',authorized:false,history:[]},...changes};
  historyRows=past;
  updateChat();
};
const chat=$('messages').children;
const latest=()=>chat.at(-1).innerHTML;
const all=()=>chat.map(x=>x.innerHTML).join('\n');
"""


@unittest.skipUnless(NODE, "Node is optional for the local dashboard tests")
class RepeatPresentation(unittest.TestCase):
    def run_chat(self, assertions):
        source, marker, _ = APP.read_text(encoding="utf-8").partition(
            "document.addEventListener('click'")
        self.assertTrue(marker)
        result = subprocess.run([NODE, "-"], input="\n".join((HARNESS, source, DATA, assertions)),
                                capture_output=True, encoding="utf-8", timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_history_is_bounded_by_mint_time_role_and_approval(self):
        self.run_chat(r"""
const a=row(8,4), prior=row(7,2);
const before=JSON.stringify(a);
show([a],[row(9,11),a,prior,prior,row(6,8),row(5,10,'x',{mint:other}),
          row(4,10,'x',{source:'mock'}),row(3,10,'x',{at:a.at+1}),
          row(2,11,'x',{approved:true}),row(1,11)]);
assert.match(latest(),/Recheck · \$TEST/);
assert.match(latest(),/Vetoed/);
assert.match(latest(),/4\/12 yes/);
assert.match(latest(),/Best 8\/12 in 3 recent checks/);
assert.match(latest(),/Previously 2\/12 · Same reason/);
assert.match(latest(),/Risk Gate · Exit unsupported/);
assert.match(latest(),/View all 12 votes/);
assert.equal(selected.get(key(a)),a);
assert.equal(JSON.stringify(a),before);
const n=chat.length;
updateChat();
assert.equal(chat.length,n);
for(const invalid of [{mint:other},{legacy_roles:true},{faults:['fault']},
                       {entered:true},{approved:true},{yes:12},{votes:[]}]){
  historyRows=[{...prior,...invalid}];
  assert.equal(recheck(a),'');
}
historyRows=[{...prior,symbol:'OLD'}];
assert.match(recheck(a),/2 recent checks/);
""")

    def test_consolidates_only_adjacent_identical_rejections(self):
        self.run_chat(r"""
show([row(1)]);
assert.match(latest(),/class="verdict"/);
show([row(2)],[row(2),row(1)]);
const n=chat.length, old=chat.at(-1);
assert.match(latest(),/Votes unchanged · Same reason/);
assert.doesNotMatch(latest(),/class="verdict"/);
show([row(3)],[row(3),row(2),row(1)]);
assert.equal(chat.length,n);
assert.equal(chat.at(-1),old);
assert.match(latest(),/3 recent checks/);
assert.ok(latest().includes('data-scan="3-'+mint+'"'));
show([row(4,3,'High impact')],[row(3)]);
assert.equal(chat.length,n+1);
assert.match(latest(),/Votes unchanged · Reason changed/);
assert.match(latest(),/High impact/);
const changed=row(5,3,'High impact');
changed.votes[0].vote='NO';changed.votes[3].vote='YES';
show([changed],[row(4,3,'High impact')]);
assert.equal(chat.length,n+2);
assert.match(latest(),/Different voters backed it/);
show([row(6,4,'High impact')],[changed]);
assert.match(latest(),/Previously 3\/12/);
assert.equal(chat.length,n+3);
""")

    def test_wallet_alerts_fills_and_other_batch_changes_are_preserved(self):
        self.run_chat(r"""
const batch=(i,detail='Pending')=>[row(i),row(i,2,'Blocked',{mint:other,dev_status:detail})];
show(batch(2),[row(1)]);
const n=chat.length;
assert.match(latest(),/2 reviewed · 2 vetoed/);
show(batch(3,'Verified'),[row(2)]);
assert.equal(chat.length,n+1);
message('Question',now,'',true);
show(batch(4,'Verified'),[row(3)]);
assert.equal(chat.length,n+3);
assert.match(all(),/Question/);
book().pending=true;
book().history=[{fill_id:'buy',symbol:'FILLED',at:now,amount:.5,action:'BUY'}];
updateChat();
assert.match(latest(),/Confirmed buy/);
assert.match(all(),/submitted transaction may still settle/);
const count=chat.length;
updateChat();
assert.equal(chat.length,count);
statusData.at=now-400;
book().history.push({fill_id:'exit',symbol:'FILLED',at:now,action:'STOP',pnl:-.1});
updateChat();
assert.match(latest(),/Confirmed exit/);
show(batch(5,'Verified'),[row(4)]);
assert.match(all(),/Confirmed exit/);
assert.match(all(),/Confirmed buy/);
const approved=row(6,10,'Clear',{mint:other,symbol:'OTHER',approved:true,vetoes:[],action:'Awaiting wallet checks'});
approved.votes[0].vote='NO';approved.votes.at(-1).vote='YES';
show([row(6,11),approved],[row(5,11)]);
assert.match(latest(),/\$OTHER.*cleared the vote/);
assert.doesNotMatch(latest(),/Recheck/);
""")

    def test_older_refreshes_focus_and_direct_questions(self):
        self.run_chat(r"""
const old=row(1,3,'entry unsupported intermediate asset');
const latestRow=row(2,3,'exit unsupported SOL bridge');
show([latestRow],[old]);
assert.match(latest(),/sell route needs an unsupported swap through SOL/);
assert.match(latest(),/Reason changed/);
const n=chat.length;
show([old],[]);
assert.equal(chat.length,n);
document.activeElement=chat.at(-1);
const current=row(3,3,'exit unsupported SOL bridge');
show([current],[latestRow,old]);
assert.equal(chat.length,n+1);
assert.equal(chat.at(-2),document.activeElement);
ask('Why did you reject $TEST?');
assert.match(latest(),/Recheck · \$TEST/);
assert.match(latest(),/3 recent checks/);
assert.match(latest(),/class="verdict"/);
statusData.at=now-400;
ask('Why did you reject $TEST?');
assert.match(latest(),/Saved decision/);
assert.doesNotMatch(latest(),/Recheck/);
show([row(4,3,'Blocked',{faults:['read failed']})],[current]);
assert.match(latest(),/A voter failed/);
assert.doesNotMatch(latest(),/Recheck/);
""")

    def test_stale_status_and_untrusted_text(self):
        self.run_chat(r"""
show([row(2)],[row(1)],{at:row(2).at-600});
assert.doesNotMatch(all(),/Recheck|class="verdict"/);
show([row(2)],[row(1)],{phase:'scanning'});
show([row(2)],[row(1)],{cycle:3});
assert.doesNotMatch(all(),/Recheck|class="verdict"/);
show([row(2,3,'<svg onload="alert(1)">',{symbol:'<img src=x>'})],[row(1)]);
assert.match(latest(),/Recheck/);
assert.match(latest(),/&lt;img src=x&gt;/);
assert.match(latest(),/&lt;svg onload=&quot;/);
assert.doesNotMatch(latest(),/<img|<svg onload|recommend/i);
const plain=row(3,3,'ok',{vetoes:[]});
plain.votes[0].vote='NO';plain.votes.at(-1).vote='YES';
show([plain],[row(2)]);
assert.match(latest(),/Rejected/);
assert.match(latest(),/Needs 10 yes votes/);
assert.match(latest(),/Reason changed/);
""")
