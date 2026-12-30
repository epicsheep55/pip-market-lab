'use strict';
// One offline command reproduces both rejected proposals, then verifies the replacement.
const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
const {baseline,helpers,fail,evaluate,entry}=require('./fixture.cjs');
const {stage,sha,render,STAGE1}=require('./display.cjs');
const adverse=require('./adverse.cjs');
const edges=require('./edges.cjs');
function preserved() {
  const read=p=>fs.readFileSync(path.join(__dirname,'..',p,'stage/dashboard/web/app.js'),'utf8');
  const first=read('initial'),second=read('combined');
  assert.equal(sha(first),STAGE1);
  assert.equal(sha(second),'962a84c3be9454c6f27ca36118bb910367559597907852906efd45347743874d');
  const old=adverse.check(first);
  assert.equal(old.failures.length,130);
  assert.equal(edges.edges(second).missed.length,5);
}
function preserveDefer(source) {
  const baselineHelpers=helpers(baseline()),now=helpers(source),display=render(source);
  const reasons=[
    'Quote deferred · required Sniper chart check failed',
    'Quote deferred · Smart Money, Dev Check and Volume Flow cannot pass',
    'Quote deferred · at least three independent checks cannot pass',
    'Quote skipped after a failed safety check',
    'Quote skipped · no verified recent independent sale',
    'Quote skipped · account is unavailable or full',
    'Quote skipped · route preparation unavailable',
    'Quote skipped · public reader unavailable',
    'Indicative route unavailable'
  ];
  for(const reason of reasons) {
    const row=fail(reason);
    const x=evaluate(now,[row]);
    assert.deepEqual(x,evaluate(baselineHelpers,[row]),reason);
    const single=display([row]);
    assert.doesNotMatch(single.html,/route refused|price impact over|expired/i);
    const pair=[row,fail(entry)];
    const combined=evaluate(now,pair);
    assert.equal(combined.label,reason.startsWith('Quote ')?'Unsupported':'Unverified');
    assert.equal(combined.verified,0);
    assert.match(combined.note,/Buy route refused/);
    assert.doesNotMatch(combined.note,/Sell route refused/);
    assert.match(combined.note,reason.startsWith('Quote ')?/1 of 2 candidates/:/2 of 2 candidates/);
    assert.match(display(pair).summary,/Complete reviews 0 of 2/);
  }
  return 2*reasons.length;
}
function run() {
  const source=stage();
  preserved();
  assert.equal(adverse.run().failures.length,0);
  assert.equal(edges.run().missed.length,0);
  const deferred=preserveDefer(source);
  assert.equal(sha(stage()),sha(source));
  console.log('PASS both earlier failures reproduced, revised display checked, '+deferred+' skip, defer or unavailable examples.');
}
if(require.main===module)run();
module.exports={run,preserveDefer};
