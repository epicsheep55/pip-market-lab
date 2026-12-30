'use strict';
// Read only sanitized producer output. No browser or service is involved.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const assert=require('node:assert/strict');
const data=JSON.parse(fs.readFileSync(path.join(__dirname,'Projection.json'),'utf8'));
const code=fs.readFileSync(process.argv[2]||path.join(__dirname,'..','quote.js'),'utf8');
const expected={
  // Sent, skipped, complete, failed, latest expiry relative to fixture time.
  checked_buy_first:[1,0,1,0,15],expired_buy_only:[1,0,1,0,-5],mixed_pair_ages:[2,0,2,0,31],
  no_requests:[0,3,0,0,null],risk_single:[0,1,0,0,null],risk_triple:[0,3,0,0,null],
  buy_refused:[1,0,0,1,null],sell_refused:[1,0,0,1,null],
  buy_timeout:[1,0,0,1,null],sell_timeout:[1,0,0,1,null],
  mixed_outcomes:[2,1,1,1,28],deferred:[0,1,0,0,null],no_candidates:[0,0,0,0,null],
  wrong_plural:[0,1,0,0,null],wrong_singular:[0,2,0,0,null],
  covered_risk_outage:[1,0,1,0,30],older_scan:[1,0,1,0,25],
};
assert.deepEqual(data.map(f=>f.id).sort(),Object.keys(expected).sort());
const snapshots=data.slice();
const first=data.find(f=>f.id==='checked_buy_first');
for(const delta of [-1,0,1])snapshots.push({...first,now:first.status.quote_monitor.fresh_until+delta});
const sandbox=vm.createContext({payload:JSON.stringify(snapshots)},{codeGeneration:{strings:false,wasm:false}});
const inspect=new vm.Script(code+`
JSON.stringify(JSON.parse(payload).map(f=>quoteReviewInfo(f.status,f.rows,f.current,f.now)))`);
const views=JSON.parse(inspect.runInContext(sandbox,{timeout:3000}));
for(const [i,{id,status,rows,current,now}] of data.entries()){
  const {label,count,note,detail}=views[i], m=status.quote_monitor;
  assert.deepEqual(Object.keys(status).sort(),['at','cycle','quote_monitor','risk_outage','sources']);
  assert.ok(rows.every(r=>Object.keys(r).every(k=>['quote_coverage','quote_status','quote_check'].includes(k))));
  assert.deepEqual([m.requested,m.skipped,m.complete,m.failed,m.fresh_until?m.fresh_until-now:null],expected[id],id);
  assert.equal(m.cycle,status.cycle,id);
  assert.equal(m.at,status.at,id);
  assert.equal(count,m.complete,id);
  assert.equal(m.requested+m.skipped,rows.length,id);
  assert.equal(m.complete+m.failed,m.requested,id);
  if(rows.length)assert.ok(note.includes(m.requested+' of '+rows.length+' candidate'+(rows.length===1?'':'s')+' sent for quote checks.'),id);
  else assert.ok(note.includes('No candidates. No quotes requested.'),id);
  assert.deepEqual([...note.matchAll(/\b(\d+) failed\b/g)].map(a=>+a[1]),m.failed?[m.failed]:[],id);
  assert.deepEqual([...note.matchAll(/\b(\d+) skipped\b/g)].map(a=>+a[1]),m.skipped?[m.skipped]:[],id);
  const timeout=id==='risk_single'||id==='covered_risk_outage'?'1 connection timeout':id==='risk_triple'?'3 connection timeouts':'';
  assert.equal(status.sources['RugCheck detail']||'',timeout,id);
  assert.equal(detail,timeout,id);
  assert.equal(note.includes('Risk data missing. Entries blocked.'),status.risk_outage,id);
  assert.equal(note.includes('Latest pair expiry still ahead.'),current&&!status.risk_outage&&m.fresh_until>now,id);
  assert.equal(note.includes('All recorded pairs expired.'),Boolean(m.complete&&m.fresh_until<now),id);
  assert.equal(label==='Expired',id==='expired_buy_only',id);
  assert.equal(note.includes('Buy route refused.'),['buy_refused','mixed_outcomes'].includes(id),id);
  assert.equal(note.includes('Sell route refused.'),id==='sell_refused',id);
  assert.equal(note.includes('Quote service unavailable or delayed.'),id.endsWith('_timeout'),id);
  assert.doesNotMatch(note,/trade ready|ready to trade|approved|all pairs valid|counts do not match/i);
}
const [before,edge,after]=views.slice(-3);
assert.match(before.note,/Latest pair expiry still ahead/);
assert.match(edge.note,/Latest pair expires now/);
assert.match(after.note,/All recorded pairs expired/);
console.log('Verified '+data.length+' public status samples and three deadline checks.');
