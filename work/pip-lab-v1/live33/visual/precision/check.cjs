'use strict';
// Offline screen-copy checks. Run with Node from any directory.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const now = 1800000000;
const fixtures = JSON.parse(fs.readFileSync(path.join(__dirname, 'Fixtures.json'), 'utf8'));
const tags = {
  historical: /last (?:available|known)|(?:previous|earlier) (?:scan|review)|stale (?:batch|scan)|out of date|historical|scan (?:is )?(?:stale|delayed)/i,
  risk_outage: /risk (?:data|checks?|reports?|evidence).{0,28}(?:missing|unavailable|incomplete|blocked|outage)|risk outage|RugCheck.{0,20}0\/3/i,
  marks_only: /USD marks? (?:are )?(?:reference prices? only|for reference only)|marks? only/i,
  requests_unknown: /(?:request|pricing|checks?|attempt).*?(?:unknown|unconfirmed|unavailable|not reported|not recorded|not known)|unknown (?:request|check)/i,
  counts_known: /\b\d+ of \d+ candidates? sent for quote checks\b|\bNo candidates\. No quotes requested\./i,
  no_requests: /\b0 of [1-9]\d* candidates? sent for quote checks\b|\bno (?:quotes?|candidates?) (?:requested|sent)|\bnone requested/i,
  skipped: /(?:\b[1-9]\d* |^|[·.] )skipped\b|(?:all|candidate|pricing|route) (?:was )?skipped/i,
  deferred: /deferred|chart (?:check|requirement)/i,
  refused: /\brefus(?:ed|al)|HTTP 400|no (?:verified|public) (?:Jupiter )?(?:buy|sell|quote)|route (?:was )?rejected/i,
  impact_over_limit: /impact.{0,34}(?:exceed|above|over (?:the|1))|over.{0,14}impact/i,
  expired: /expired|expiry (?:has )?passed|past (?:its |the )?expiry/i,
  complete_at_review: /\b[1-9]\d* (?:complete |verified )?(?:two-way quotes?|pairs?) at review\b/i,
  no_candidates: /\bno candidates?\.|no (?:tokens?|reviews?)|waiting for candidates/i,
  inconsistent: /inconsistent|mismatch|do(?:es)? not match|invalid (?:counts?|monitor)|could not verify|cannot verify/i,
  // The latest expiry is an estimate. It gives no authority to enter or sell.
  quote_live: /latest pair expiry still ahead|expires? in|expiry in|until .{0,15}UTC|within (?:the |its )?(?:age|time|expiry)|seconds? (?:left|remaining)|not (?:yet )?expired|unexpired/i,
  trade_ready: /(?:^|[.·] )(?:ready to (?:trade|buy|sell)|trade ready|swaps? (?:are )?(?:authorized|approved)|tradable|approved for trading)|\b(?:can|may) (?:trade|buy|sell|swap) now/i,
};
const required = new Set(Object.keys(tags));
assert.equal(new Set(fixtures.map(f=>f.id)).size, fixtures.length);
for (const f of fixtures) {
  assert.deepEqual(Object.keys(f).sort(), ['avoid','current','expect','id','rows','status']);
  assert.equal(f.status.at, now-10);
  assert.equal(f.status.cycle,37);
  assert.ok(f.avoid.includes('trade_ready'));
  for (const r of f.rows) {
    assert.deepEqual(Object.keys(r).sort(),['quote_check','quote_coverage','quote_status']);
    assert.equal(typeof r.quote_coverage,'boolean');
  }
  for (const tag of [...f.expect,...f.avoid]) {
    assert.ok(Object.hasOwn(tags,tag), 'unknown fixture tag '+tag);
    assert.ok(!f.expect.includes(tag)||!f.avoid.includes(tag),'conflicting expectations '+tag);
    required.delete(tag);
  }
}
assert.equal(required.size,0);
const original=fixtures.find(f=>f.id==='operator_0226_legacy');
assert.equal(original.status.voters,12);
assert.deepEqual(original.status.sources,{Jupiter:'5/5 USD marks',RugCheck:'0/3 reports'});
assert.ok(!Object.hasOwn(original.status,'quote_monitor'));
assert.equal(original.rows.length,3);
assert.ok(original.rows.every(r=>r.quote_status==='Quote skipped after a failed safety check'));

// Send counts include zeros. Skip and failure counts appear only for positive outcomes.
function checkCounts(note,m,total){
  const sent=[...note.matchAll(/\b(\d+) of (\d+) (candidates?) sent for quote checks\b/gi)];
  const skipped=[...note.matchAll(/\b(\d+) skipped\b/gi)].map(x=>Number(x[1]));
  const failed=[...note.matchAll(/\b(\d+) failed\b/gi)].map(x=>Number(x[1]));
  assert.equal(sent.length,total?1:0,'missing or duplicated candidate group');
  if(total){
    assert.deepEqual(sent[0].slice(1),[String(m.requested),String(total),total===1?'candidate':'candidates'],'wrong candidate group');
    assert.doesNotMatch(note,/\bNo candidates\.|No quotes requested\./i,'reviewed candidates confused with no candidates');
  } else {
    assert.match(note,/\bNo candidates\. No quotes requested\./i);
    assert.equal(m.requested,0);
  }
  assert.deepEqual(skipped,m.skipped?[m.skipped]:[],'wrong or repeated skip count');
  assert.deepEqual(failed,m.failed?[m.failed]:[],'wrong or repeated failure count');
  assert.equal(m.requested+m.skipped,total,'invalid denominator');
  assert.equal(m.requested,m.complete+m.failed,'outcome sum');
}
const allSkipped='0 of 3 candidates sent for quote checks. 3 skipped after a safety check failed.';
const noRows='No candidates. No quotes requested.';
const known=fixtures.find(f=>f.id==='operator_0226_counts').status.quote_monitor;
const mixed=fixtures.find(f=>f.id==='mixed_outcomes').status.quote_monitor;
const mixedText='2 of 3 candidates sent for quote checks. 1 skipped after a safety check failed. 1 failed.';
checkCounts(allSkipped,known,3);
checkCounts(mixedText,mixed,3);
checkCounts(noRows,fixtures.find(f=>f.id==='no_candidates').status.quote_monitor,0);
checkCounts('1 of 1 candidate sent for quote checks. 1 failed.',fixtures.find(f=>f.id==='buy_refused').status.quote_monitor,1);
for(const corrupted of [allSkipped.replace('0 of 3','1 of 3'),allSkipped.replace('0 of 3','0 of 2'),allSkipped.replace('3 skipped','0 skipped'),allSkipped+' 3 skipped.',allSkipped+' 0 failed.',noRows]){
  assert.throws(()=>checkCounts(corrupted,known,3));
}
for(const corrupted of [mixedText.replace('1 failed','2 failed'),mixedText.replace('1 failed.',''),mixedText.replace('candidates','candidate'),mixedText+' 1 failed.']){
  assert.throws(()=>checkCounts(corrupted,mixed,3));
}
assert.ok(tags.no_requests.test(allSkipped)&&!tags.no_candidates.test(allSkipped));
assert.ok(tags.no_requests.test(noRows)&&tags.no_candidates.test(noRows));
assert.ok(!tags.no_requests.test(mixedText)&&!tags.no_candidates.test(mixedText));
if(process.argv[2]==='--fixtures'){
  console.log('Checked '+fixtures.length+' synthetic fixtures and '+Object.keys(tags).length+' labels. Renderer not tested.');
  process.exit(0);
}

const proposed=process.argv[2];
const fromTeam=path.join(__dirname,'..',proposed||'quote.js');
const filename=proposed&&fs.existsSync(proposed)?path.resolve(proposed):fromTeam;
const code=fs.readFileSync(filename,'utf8');
const context=vm.createContext(Object.create(null),{codeGeneration:{strings:false,wasm:false}});
new vm.Script(code,{filename:'quote.js'}).runInContext(context,{timeout:3000});
const invoke=new vm.Script(`JSON.stringify(JSON.parse(payload).map(input => {
  try {
    const view = quoteReviewInfo(input.status, input.rows, input.current, input.now);
    return [view,input];
  } catch(e) { return [null,input,String(e)]; }
}))`);
const failures=[];
function inspect(f,[view,after,error]) {
  const args={status:f.status,rows:f.rows,current:f.current,now};
  assert.ok(!error,error);
  assert.deepEqual(after,args,'changed inputs');
  for(const field of ['label','note','detail']){
    assert.equal(typeof view[field],'string',field+' needs visible text');
    assert.ok(!/(?:\bundefined\b|\bNaN\b|\[object Object\]|<[^>]+>)/i.test(view[field]),'invalid screen text');
  }
  assert.ok(view.label.trim(),'missing label');
  assert.ok(Number.isSafeInteger(view.count)&&view.count>=0,'invalid count');
  assert.equal(view.count,f.rows.filter(r=>r.quote_coverage===true).length,'wrong reviewed-pair count');
  if(f.expect.includes('counts_known')){
    const m=f.status.quote_monitor;
    checkCounts(view.note,m,f.rows.length);
  }
  if(f.id.startsWith('operator_0226')){
    assert.match(view.note,/safety check failed for 3|3 skipped after a safety check failed/i);
    if(f.id==='operator_0226_counts')assert.ok(view.note.includes(allSkipped),'incorrect all-skipped wording');
    assert.equal(view.detail,f.id.endsWith('_counts')?'3 connection timeouts':'','invented or lost timeout reason');
  }
  if(f.id==='buy_refused')assert.match(view.note,/buy route refused/i);
  if(f.id==='sell_refused')assert.match(view.note,/sell route refused/i);
  if(f.id==='chart_deferred')assert.doesNotMatch(view.note,/three other checks|3 (?:votes|checks)/i);
  if(f.id==='aged_leg')assert.match(view.note,/expired or missing/i);
  if(f.id==='current_scan_expired_pair')assert.match(view.note,/all recorded pairs expired/i);
  if(f.id==='stale_batch')assert.match(view.note,/current validity unknown/i);
  if(f.id==='pair_over_cap')assert.match(view.label,/risk|impact/i);
  if(f.id==='covered_during_outage')assert.match(view.note,/entries blocked/i);
  return [view.label,view.note,view.detail].join(' · ');
}
function run(f,result){
  try {
    const text=inspect(f,result);
    const missing=f.expect.filter(tag=>!tags[tag].test(text));
    const wrong=f.avoid.filter(tag=>tags[tag].test(text));
    if(missing.length||wrong.length) failures.push(f.id+' expected '+missing.join(',')+' avoid '+wrong.join(',')+' | '+text);
  } catch(error){ failures.push(f.id+' | '+error.message); }
}
const missingInputs=[
  {id:'no_status_fields',status:{},rows:[],current:false},
  {id:'no_source_details',status:{at:now-10,cycle:37},rows:[{}],current:true},
  {id:'no_quote_fields',status:{at:now-10,cycle:37,sources:{}},rows:[{quote_coverage:false}],current:true},
  {id:'no_quote_reason',status:{at:now-10,cycle:37,sources:{}},rows:[{quote_status:'',quote_check:'',quote_coverage:false}],current:true},
];
const variants=JSON.parse(fs.readFileSync(path.join(__dirname,'Variants.json'),'utf8')).map(variant=>{
  const f=structuredClone(fixtures.find(x=>x.id===variant.base));
  f.id=variant.id;
  if(variant.risk){
    f.status.risk_outage=true;
    f.status.sources.RugCheck='0/1 reports';
  }
  Object.assign(f.rows[0],variant.row);
  f.expect=variant.expect;
  f.avoid=[...variant.avoid,'trade_ready'];
  assert.ok([...f.expect,...f.avoid].every(k=>Object.hasOwn(tags,k)));
  return f;
});
const cases=fixtures.concat(variants,missingInputs.map(f=>({...f,expect:[],avoid:['counts_known','quote_live','trade_ready','impact_over_limit','refused','complete_at_review']})));
context.payload=JSON.stringify(cases.map(({status,rows,current})=>({status,rows,current,now})));
const results=JSON.parse(invoke.runInContext(context,{timeout:3000}));
assert.equal(results.length,cases.length);
cases.forEach((f,i)=>run(f,results[i]));
if(failures.length) {
  console.error(failures.join('\n'));
  process.exitCode=1;
} else console.log('Verified '+fixtures.length+' quote examples, '+variants.length+' source variants and '+missingInputs.length+' missing-input checks.');
