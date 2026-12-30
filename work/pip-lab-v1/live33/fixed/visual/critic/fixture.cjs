'use strict';
// Only the text-to-label helpers. No DOM, dashboard startup, fetch or provider.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const hash = s => require('node:crypto').createHash('sha256').update(s).digest('hex');
const baseline = () => {
  const raw = fs.readFileSync(path.join(__dirname,'../../../operator/trial02/dashboard/web/app.js'));
  assert.equal(hash(raw),'ff309dcc6977b63a6fc20cbf8b740d7e85930ad53d7aedd3a7222ce81ed537b8');
  return raw.toString('utf8');
};
const now = 1800000000;
const text = 'Jupiter · 0.50 → 0.495000 USDC min, before network costs · Highest impact ';
const pair = {quote_coverage:true, quote_status:'Two-way quote checked', quote_check:text+'0.900%'};
const risky = {...pair, quote_check:text+'above 1%'};
const historic = {quote_coverage:true};
const fail = (status,check='not checked') => ({quote_coverage:false,quote_status:status,quote_check:check});
const entry = 'entry unsupported route split';
const exit = 'exit unsupported SOL bridge';
const aged = 'exit expired round trip';
const skipped = 'Quote skipped after a failed safety check';
const uncertain = 'Entry quote expired or missing';
const absent = 'Missing full entry and exit quotes';
const ambiguous = 'exit unsupported or inconsistent route preview';
const bad = 'SYNTHETIC_EXTRA_TEXT';
const src = {key:'quote',label:'Entry/exit'};

function helpers(source) {
  const a=source.indexOf('const textValue='), b=source.indexOf('function evidenceHint(',a);
  assert.ok(a>0 && b>a,'Cannot locate isolated quote helpers');
  const program="'use strict'; const statusData={sources:{}};\n"+source.slice(a,b)+
    '\n({quoteObservation,quoteReviewInfo,evidenceFor,sourceReview,stateTone})';
  return vm.runInNewContext(program,Object.create(null),{
    timeout:2000,contextCodeGeneration:{strings:false,wasm:false}
  });
}

function evaluate(h,rows,opts={}) {
  const at=now-10, cycle=7;
  const complete=rows.filter(r=>r.quote_coverage===true).length;
  const skipped=rows.filter(r=>/^Quote (?:skipped|deferred) /.test(r.quote_status)).length;
  const requested=rows.length-skipped;
  const monitor={at,cycle,complete,requested,skipped,failed:requested-complete,
      fresh_until:complete?now+20:0,...opts.monitor};
  const status={at,cycle,risk_outage:false,sources:{Jupiter:'3/3 USD marks'},...opts.status};
  if(!opts.legacy) status.quote_monitor=monitor;
  const current=opts.current??true;
  const before=JSON.stringify([status,rows]);
  const info=h.quoteReviewInfo(status,rows,current,opts.now??now);
  const states=rows.map(r=>h.evidenceFor(src,r,current).state);
  const summary=h.sourceReview(src,rows);
  const out={...info,kinds:rows.map(h.quoteObservation),states,
    verified:summary.verifiedCount,reported:summary.count,tones:states.map(h.stateTone)};
  assert.equal(JSON.stringify([status,rows]),before,'UI helpers changed their input');
  return JSON.parse(JSON.stringify(out));
}

const contradictions=[
  ['opposite sides',fail(entry,exit)],
  ['wrong side reversed',fail(exit,entry)],
  ['expired vs unsupported',fail(entry,aged)],
  ['unsupported vs ambiguous expiry',fail(entry,uncertain)],
  ['unsupported vs absent',fail(exit,absent)],
  ['unsupported vs skipped',fail(exit,skipped)],
  ['skipped vs unsupported',fail(skipped,entry)],
  ['unsupported vs covered',fail(entry,'Two-way quote checked')],
  ['unsupported vs recorded',fail(exit,pair.quote_check)],
  ['unsupported vs impact',fail(entry,risky.quote_check)],
  ['prefix accepts junk',fail('entry unsupportedXYZ')],
  ['suffix',fail(exit+' '+bad)],
  ['extra line',fail(exit+'\n'+entry)],
  ['untrusted ancillary field',fail(exit,'Jupiter USD 0.123 '+bad)],
  ['invalid ancillary type',fail(entry,{reason:exit})],
  ['ambiguous preview',fail(ambiguous)],
  ['ambiguous unsupported',fail('entry missing or unsupported route')],
];

function before() {
  const h=helpers(baseline());
  const test=(row,ops)=>evaluate(h,[row],ops);
  const first=test(contradictions[0][1]);
  assert.equal(first.label,'Refused');
  assert.match(first.note,/Buy route refused/);
  assert.doesNotMatch(first.note,/Sell route/);
  assert.equal(test(fail('entry unsupportedXYZ')).label,'Refused');
  assert.equal(test(fail(ambiguous)).label,'Refused');
  assert.equal(test(fail(aged)).note,test(fail(uncertain)).note);
  assert.equal(test(fail('entry no public Jupiter quote (HTTP 400)')).note,test(fail(entry)).note);
  const over=test(fail(exit+' · Impact 1.04% exceeds the 1% cap'));
  assert.equal(over.label,'Risk flag');
  assert.doesNotMatch(over.note,/route/i);
  assert.deepEqual([test(historic,{legacy:true}).reported,test(historic,{legacy:true}).verified],[1,0]);
  const overclaim=contradictions.filter(([_,row])=>/route refused/i.test(test(row).note)).length;
  return {count:contradictions.length,specificSideOnUncertainRows:overclaim,first:first.note};
}
module.exports={helpers,baseline,evaluate,before,now,pair,risky,historic,fail,entry,exit,aged,
  skipped,uncertain,absent,ambiguous,bad,contradictions};
if(require.main===module) console.log(JSON.stringify(before()));
