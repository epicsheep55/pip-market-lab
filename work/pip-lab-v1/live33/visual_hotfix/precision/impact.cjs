'use strict';
// Isolated impact/skip regression. No test framework, app startup, fetch or browser.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const assert=require('node:assert/strict');
const baseline=process.argv[2]==='--trial';
const root=path.resolve(__dirname,baseline?'../../operator/trial01':'../stage');
const source=fs.readFileSync(path.join(root,'dashboard/web/app.js'),'utf8');
const split=source.indexOf("document.addEventListener('click'");
assert.ok(split>0,'Missing pre-startup boundary');
const prefix=source.slice(0,split);
for(const fn of ['evidenceState','evidenceFor','sourceReview','evidenceHint','quoteReviewInfo'])
  assert.ok(prefix.includes('function '+fn+'('),'Missing '+fn);
const script=new vm.Script(`
const elements=new Map();
const document={querySelectorAll:()=>[],getElementById:key=>{
  if(!elements.has(key))elements.set(key,{dataset:{},open:true});
  return elements.get(key);
}};
`+prefix+`
JSON.stringify((()=>{
  const src=inputFor('SNIPER_EXEC');
  const row=quote_status=>({quote_coverage:false,quote_status});
  const buy=row('Impact 1.000001% exceeds the 1% cap on entry · exit quote skipped');
  const preview=row('Jupiter estimate · Impact 1.25% exceeds the 1% cap on entry · exit quote skipped');
  const sell=row('Impact 1.37% exceeds the 1% cap on exit');
  const hard=row('Quote skipped after a failed safety check');
  const unknown=row('Unknown price impact');
  const bare={quote_coverage:true};
  const covered={quote_status:'Two-way quote checked',quote_coverage:true,
    quote_check:'Jupiter · 0.50 → 0.480000 USDC min, before network costs · Highest impact 0.210%'};
  const conflict={...hard,quote_coverage:true};
  function assess(rows){
    const before=JSON.stringify(rows);
    const item=sourceReview(src,rows);
    return {count:item.count,state:item.state,hint:evidenceHint(item,rows),
            unchanged:JSON.stringify(rows)===before};
  }
  function monitor(rows,requested,complete,failed,skipped){
    const cycle=7,at=1000;
    return quoteReviewInfo({cycle,at,risk_outage:false,quote_monitor:{
      cycle,at,requested,complete,failed,skipped,fresh_until:complete?1030:0}},rows,true,1001);
  }
  function summary(quote){
    const row={source:'live',votes:[],vetoes:[],faults:[],x_coverage:true,tg_coverage:true,
      volume_coverage:true,migration_coverage:true,dev_coverage:true,...quote};
    statusData={sources:{},scans:[row],portfolio:{risk_mode:'fixed'},limits:fixed,paper:false};
    const original=JSON.stringify(statusData),direct=sourceReview(src),s=sourceSummary();
    const item=s.items.find(i=>i.src.key==='quote');
    currentView='checks';
    drawChecks();
    const card=elements.get('evidenceChecks').innerHTML.split('data-evidence="quote"')[1].split('</button>')[0];
    openSource('quote');
    const sheet=elements.get('modalBody').innerHTML;
    return {count:item.count,verified:item.verifiedCount,reported:direct.count,
      status:item.state,label:s.label,gap:s.gaps.some(i=>i.src.key==='quote'),
      unchanged:JSON.stringify(statusData)===original,card,sheet};
  }
  return {
    states:[buy,preview,sell,hard,unknown].map(r=>evidenceFor(src,r).state),
    legacy:assess([buy,preview,sell,bare]),reverse:assess([bare,sell,preview,buy]),
    complete:assess([covered,hard,buy]),bad:assess([conflict]),
    attempted:monitor([buy],1,0,1,0),skipped:monitor([hard],0,0,0,1),
    noProof:monitor([bare],1,1,0,0),badProof:monitor([conflict],1,1,0,0),
    present:monitor([covered],1,1,0,0),
    bareSummary:summary(bare),coveredSummary:summary(covered),badSummary:summary(conflict),
    literalSummary:summary({quote_coverage:1}),impactSummary:summary(buy)
  };
})())`,{filename:'isolated-quote-review.js'});
const r=JSON.parse(script.runInNewContext(Object.create(null),{
  timeout:3000,contextCodeGeneration:{strings:false,wasm:false}
}));
assert.deepEqual(r.states,['Risk flag','Risk flag','Risk flag','Skipped','Missing evidence']);
for(const v of [r.legacy,r.reverse,r.complete]){
  assert.equal(v.state,'Risk flag');
  assert.match(v.hint,/price impact over limit/i);
  assert.equal(v.unchanged,true);
}
assert.equal(r.complete.count,1);
assert.equal(r.bad.count,0);
assert.match(r.attempted.note,/1 of 1 candidate sent for quote checks/);
assert.match(r.attempted.note,/1 failed/);
assert.match(r.attempted.note,/price impact over 1%/i);
assert.doesNotMatch(r.attempted.note,/\bskipped\b/i);
assert.match(r.skipped.note,/0 of 1 candidate sent for quote checks/);
assert.match(r.skipped.note,/1 skipped after a safety check failed/);
assert.doesNotMatch(r.skipped.note,/price impact|1 failed/i);
for(const v of [r.noProof,r.badProof]){
  assert.doesNotMatch(v.note,/expiry still ahead|expires now|trade ready/i);
  assert.notEqual(v.label,'At review');
}
assert.match(r.present.note,/Latest pair expiry still ahead/);
assert.equal(r.legacy.count,baseline?0:1,'Legacy coverage count');
assert.equal(r.reverse.count,baseline?0:1,'Order-independent coverage count');
for(const v of [r.bareSummary,r.badSummary,r.literalSummary,r.impactSummary]){
  assert.equal(v.count,0);
  if(!baseline)assert.equal(v.verified,0);
  assert.equal(v.gap,true);
  assert.equal(v.label,'5 of 6 checks');
  assert.equal(v.unchanged,true);
  assert.match(v.card,/0\/1/);
  assert.doesNotMatch(v.card,/pill green|>Complete</);
  assert.match(v.sheet,/Complete reviews<\/dt><dd>0 of 1/);
}
assert.equal(r.bareSummary.reported,baseline?0:1);
assert.equal(r.bareSummary.status,'Unverified');
assert.equal(r.coveredSummary.count,1);
assert.equal(r.coveredSummary.label,'6 of 6 checks');
assert.match(r.coveredSummary.card,/1\/1/);
assert.match(r.coveredSummary.sheet,/Complete reviews<\/dt><dd>1 of 1/);
console.log(baseline?'Trial reproduced the missing historical count in both row orders.':
  'Staged build retained one historical count in both orders, with correct impact and skip reasons and no false validity.');
