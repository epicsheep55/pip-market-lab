// Only two pinned, pure frontend functions. No page, application imports or live data.
const fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const assert = require('node:assert/strict');
const text = fs.readFileSync(path.join(__dirname, 'Frontend.txt'), 'utf8');
assert.equal(require('node:crypto').createHash('sha256').update(text).digest('hex'),
  'ea376aa480d7b730ddcfac020000e2501244f43c05e07bd1f801efb49d7ce38b');
const ctx = {};
vm.runInNewContext(text, ctx, {timeout:1000, contextCodeGeneration:{strings:false,wasm:false}});
const pair = {quote_coverage:true,quote_status:'Two-way quote checked',quote_check:'Two-way quote checked'};
const safety = {quote_coverage:false,quote_status:'Quote skipped after a failed safety check'};
const timeout = {quote_coverage:false,quote_status:'exit quote timed out'};
const deferred = {quote_coverage:false,quote_status:'Quote deferred · required Sniper chart check failed'};
const mixed = [pair,safety,timeout], results = [];
const monitor = (skipped,failed,complete,fresh_until,at=998) =>
  ({cycle:8, at, skipped, requested:failed+complete, failed, complete, fresh_until});
const base = monitor(1,1,1,1030);
function test(name,rows,m,label,note,options={}) {
  const status = {cycle:8,at:998,risk_outage:false,...options};
  if (m!==undefined) status.quote_monitor=m;
  const res = ctx.quoteReviewInfo(status,rows,1000-status.at<=95,1000);
  assert.equal(res.label,label,name);
  assert.equal(res.count,rows.filter(r=>r.quote_coverage===true).length,name);
  assert.ok(res.note.includes(note), name);
  if (note.includes('unknown') || label==='Unverified')
    assert.doesNotMatch(res.note,/expiry still ahead|expires now/,name);
  results.push([name,label,res.count,note]);
  return res.note;
}
assert.deepEqual(mixed.map(ctx.quoteObservation),['pair','safety','unavailable']);
const note = test('mixed',mixed,base,'Partial','Latest pair expiry still ahead.');
for (const t of ['2 of 3','1 skipped after a safety check failed.','1 failed.','Quote service unavailable or delayed.'])
  assert.ok(note.includes(t));
assert.match(test('risk_outage',mixed,base,'Partial','Current validity unknown.',{risk_outage:true}),/Entries blocked/);
test('two_pairs',[pair,pair],monitor(0,0,2,1030),'At review','Latest pair expiry still ahead.');
test('exact',[pair],monitor(0,0,1,1000),'At review','Latest pair expires now.');
test('expired',[pair],monitor(0,0,1,999.875),'Expired','All recorded pairs expired.');
test('safety',[safety],monitor(1,0,0,0),'Skipped','1 skipped after a safety check failed.');
test('defer_100',[deferred],monitor(1,0,0,0,900),'Earlier scan','Pricing deferred.',{at:900});
test('stale_140',[pair],monitor(0,0,1,909,860),'Earlier scan','All recorded pairs expired.',{at:860});
test('empty',[],monitor(0,0,0,0),'No reviews','No candidates. No quotes requested.');
// Invalid inputs retained by the server as historical rows without a monitor
// collapse to this single identical frontend input, independent of the cause.
assert.match(test('omitted_monitor',mixed,undefined,'Partial','Current validity unknown.'),/count unavailable/);
for (const [name,change] of Object.entries({
  impossible_sum:{failed:2}, wrong_skips:{skipped:2,requested:1,failed:0}, bool_count:{complete:true},
  wrong_cycle:{cycle:9}, wrong_publication:{at:999}, too_far:{fresh_until:1059}, nonfinite:{fresh_until:NaN}
})) test(name,mixed,{...base,...change},'Unverified','Quote counts do not match this scan.');
// These injected values cannot be rejected using only the browser-visible fields.
test('forged_within_bounds',mixed,{...base,fresh_until:1031},'Partial','Latest pair expiry still ahead.');
test('equal_numeric_type',mixed,{...base,at:JSON.parse('998.0')},'Partial','Latest pair expiry still ahead.');
assert.equal(results.length,19);
const out = JSON.stringify({columns:['fixture','label','historical_pairs','required_text'],results});
if (process.argv[2]==='--preview') process.stdout.write(out);
else {
  assert.deepEqual(JSON.parse(out),JSON.parse(fs.readFileSync(path.join(__dirname,'Result.json'),'utf8')));
  console.log('Verified 19 cases including one numeric-equivalence control');
}
