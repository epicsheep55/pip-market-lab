'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),vm=require('node:vm'),crypto=require('node:crypto');
const read=n=>fs.readFileSync(path.join(__dirname,n),'utf8');
const first=JSON.parse(read('FirstFailure.json')),second=JSON.parse(read('SecondFailure.json')),samples=JSON.parse(read('Attacks.json'));
const initial=read('../initial/quote.js');
assert.equal(crypto.createHash('sha256').update(initial).digest('hex'),first.sha256);
const clone=x=>JSON.parse(JSON.stringify(x));
function load(src){
 const ctx=vm.createContext(Object.create(null),{codeGeneration:{strings:false,wasm:false}});
 vm.runInContext(src,ctx,{timeout:500});
 return (status,rows,current=true,now=first.now)=>{
  ctx.args=[status,rows,current,now];
  const before=JSON.stringify(ctx.args);
  const out=clone(vm.runInContext('quoteReviewInfo(...args)',ctx,{timeout:500}));
  assert.equal(JSON.stringify(ctx.args),before,'mutated input');
  assert.deepEqual(Object.keys(out).sort(),['count','detail','label','note']);
  for(const k of ['label','note','detail'])assert.equal(typeof out[k],'string');
  assert(Number.isSafeInteger(out.count)&&out.count>=0&&out.count<=rows.length);
  assert.doesNotMatch(JSON.stringify(out),/DO_NOT_RENDER|UNTRUSTED|<[^>]*>|ready for review|ready to (?:buy|trade)|approved|executable|all pairs valid/i);
  return out;
 };
}
const old=load(initial),current=load(read('../quote.js'));
const status={at:first.at,cycle:first.cycle,risk_outage:false,quote_monitor:first.quote_monitor};
const marked=q=>({...first.row,quote_check:q});
const future=/Latest pair expiry still ahead/i;
let n=0;
function check(test,condition){assert(condition,test);n++;}
for(const text of first.quote_checks){
 const row=marked(text),before=old(status,[row]),after=current(status,[row]);
 assert.deepEqual(before,first.observed);
 check(text,after.count===0&&after.label==='Unverified'&&!future.test(after.note));
}
assert.equal(samples.length,43);assert.equal(new Set(samples.map(x=>x.id)).size,43);
for(const a of samples){
 const z=current(a.status,a.rows,a.current);
 const mixed=['mixed-skipped','mixed-rejected'].includes(a.id);
 if(mixed)check(a.id,z.label==='Partial'&&z.count===1&&/at review/i.test(z.note)&&!/all.*(fresh|current)/i.test(z.note));
 else check(a.id,!future.test(z.note));
 if(a.id==='expired-while-current')assert.equal(z.label,'Expired');
 if(a.id==='stale-panel')assert.match(z.note,/earlier/i);
 if(a.status.risk_outage===true)assert.match(z.note,/risk data missing.*blocked/i);
 assert.equal(z.detail,'');
}
function quote(p){return marked('Jupiter \u00b7 0.50 \u2192 0.496000 USDC min, before network costs \u00b7 Highest impact '+p+'%');}
const flagged=current(status,[quote('above 1')]);
check('literal over-cap',flagged.count===1&&flagged.label==='Risk flag'&&/over 1%/i.test(flagged.note)&&!future.test(flagged.note));
for(const p of ['0.999','1.000']){
 const z=current(status,[quote(p)]);
 check('recorded '+p,z.count===1&&z.label==='At review'&&future.test(z.note));
}
for(const p of [null,{},[],false,'Not requested','exit unsupported intermediate asset']){
 const z=current(status,[marked(p)]);
 check('malformed check '+JSON.stringify(p),z.count===0&&!future.test(z.note));
}
// Initial test treated equality as expired. The producer confirms strict expiry only after this instant.
const deadline=first.quote_monitor.fresh_until;
const justBefore=current(status,[quote('0.990')],true,deadline-0.001);
check('before expiry',justBefore.label==='At review'&&future.test(justBefore.note)&&!/expires now|all recorded pairs expired/i.test(justBefore.note));
const boundary=current(status,[quote('0.990')],true,deadline);
check('expiry equality',boundary.label!=='Expired'&&/Latest pair expires now/i.test(boundary.note)&&!future.test(boundary.note)&&!/all recorded pairs expired/i.test(boundary.note));
const justAfter=current(status,[quote('0.990')],true,deadline+0.001);
check('after expiry',justAfter.label==='Expired'&&/all recorded pairs expired/i.test(justAfter.note)&&!future.test(justAfter.note));
const two={...status,quote_monitor:{...first.quote_monitor,requested:2,complete:2}};
const pairRows=[quote('0.500'),quote('0.999')];
const latest=current(two,pairRows);
check('latest only',latest.count===2&&future.test(latest.note)&&!/both.*(valid|current)|all.*(valid|current)/i.test(latest.note));
const past=current(two,pairRows,true,first.quote_monitor.fresh_until+1);
check('latest expired',past.count===2&&past.label==='Expired'&&/all recorded pairs expired/i.test(past.note));
const mixedRisk=current(two,[quote('0.001'),quote('above 1')]);
check('mixed over-cap',mixedRisk.count===2&&mixedRisk.label==='Risk flag'&&!future.test(mixedRisk.note));
for(const badCurrent of [0,1,'true',null,{}]){
 const z=current(status,[quote('0.500')],badCurrent);
 check('malformed current flag '+JSON.stringify(badCurrent),z.count===1&&!/Latest pair (?:expiry still ahead|expires now)/.test(z.note));
}
for(const blank of [first.row,marked(''),marked('  ')]){
 const z=current(two,[quote('0.500'),blank]);
 check('missing check '+JSON.stringify(blank),z.count===2&&/at review/.test(z.note)&&!future.test(z.note));
}
const overlong=current({...status,quote_monitor:{...first.quote_monitor,fresh_until:first.at+61}},[quote('0.990')]);
check('overlong expiry',overlong.label==='Unverified'&&!future.test(overlong.note));
for(const [reports,detail,expected] of [
 ['1/3 reports','2 connection timeouts','2 connection timeouts'],
 ['0/1 report','1 connection timeout','1 connection timeout'],
 ['1/3 reports','3 connection timeouts',''],
 ['2/2 reports','1 connection timeout',''],
 ['3/2 reports','1 connection timeout',''],
 ['1/3 reports','2 connection timeouts <b>DO_NOT_RENDER</b>',''],
 ['1/3 reports','2 connection timeouts\nDO_NOT_RENDER',''],
 ['1/3 reports',{'fake':'UNTRUSTED'},''],
 [null,'1 connection timeout','']]){
 const z=current({...status,risk_outage:true,sources:{RugCheck:reports,'RugCheck detail':detail}},[quote('0.990')]);
 check('RugCheck '+reports+' '+JSON.stringify(detail),z.detail===expected&&!future.test(z.note)&&/entries blocked/i.test(z.note));
}
assert.equal(second.quote_checks.length,2);
for(const p of second.quote_checks){
 const z=current(status,[marked(p)]);
 check('numeric over-cap '+p,['Risk flag','Unverified'].includes(z.label)&&!future.test(z.note));
}
console.log('PASS: '+n+' quote review cases, including 4 original failures reproduced and 43 monitor attacks.');
