'use strict';
// Run the original display path without a browser document, listener, storage or provider.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const raw=fs.readFileSync(path.join(__dirname,'stage/dashboard/web/app.js'),'utf8');
const boundary=raw.indexOf("document.addEventListener('click'");
assert.ok(boundary>0);
const risk='exit unsupported SOL bridge · Impact 1.04% exceeds the 1% cap';
const split='entry unsupported route split';
const missing='Missing full entry and exit quotes',aged='Exit quote expired or missing';
const expired='exit expired round trip',safety='Quote skipped after a failed safety check';
const long='entry unsupported intermediate asset · Impact 1.000000000000000001% exceeds the 1% cap';
const pair='Two-way quote checked';
const tests=[
 ['bridge',[risk],'Risk flag',['Sell route refused.','SOL','Price impact over 1%.']],
 ['buy',[long],'Risk flag',['Buy route refused.','intermediate token','Price impact over 1%.']],
 ['split',[split,safety],'Unsupported',['Buy route refused.','Unsupported split or allocation details.','1 skipped']],
 ['missing',[missing],'No pair',['Missing a complete buy and sell quote pair.']],
 ['aged',[aged],'Expired or missing',['Exit quote expired or missing.']],
 ['expired',[expired],'Expired',['The buy and sell check expired.']],
 ['mixed',[split,risk,safety],'Risk flag',['Buy route refused.','Sell route refused.','Price impact over 1%.']],
 ['stale',[pair,split],'Expired',['All recorded pairs expired.','Buy route refused.']],
 ['unknown',[risk+' FAKE'],'Unverified',['Quote details could not be verified.']]
];
function display(){
  const nodes={};
  const document={querySelectorAll:()=>[],getElementById:k=>nodes[k]??={open:true,dataset:{}}};
  return document;
}
function render(){
  const now=1800000000,at=now-9,cycle=37;
  Date.now=()=>now*1000;
  return JSON.stringify(cases.map(([name,labels])=>{
    currentView='checks';hasConnection=true;
    supervisor={state:'running',at:now,worker_pid:1,run_id:'demo'};
    const rows=labels.map((reason,i)=>({
      source:'live',symbol:['TEST A','TEST B','TEST C'][i],at,cycle,votes:[],yes:0,vetoes:[],faults:[],
      quote_status:reason,quote_coverage:reason===pair,
      quote_check:reason===pair?'Jupiter · 0.50 → 0.485000 USDC min, before network costs · Highest impact 0.210%':'Jupiter USD 0.001'
    }));
    const skipped=labels.filter(r=>r===safety).length,complete=labels.filter(r=>r===pair).length,requested=rows.length-skipped;
    statusData={pid:1,run_id:'demo',paper:false,portfolio:{risk_mode:'fixed'},limits:fixed,at,cycle,sources:{},risk_outage:false,
      scans:rows,quote_monitor:{at,cycle,skipped,requested,complete,failed:requested-complete,fresh_until:complete?now-1:0}};
    const frozen=JSON.stringify(statusData);
    drawChecks();
    openSource('quote');
    const html=$('evidenceChecks').innerHTML;
    return {name,unchanged:JSON.stringify(statusData)===frozen,
      row:html.match(/<button class="sourceRow" data-evidence="quote">.*?<\/button>/)[0],
      note:html.match(/<p id="quoteMonitor">.*?<\/p>/)[0],detail:$('modalBody').innerHTML,title:$('modalTitle').textContent};
  }));
}
const script='const document=('+display.toString()+')();\n'+raw.slice(0,boundary)+'\n;('+render.toString()+')()';
const payload=JSON.parse(new vm.Script(script).runInNewContext({cases:tests,pair,safety},
 {timeout:3000,contextCodeGeneration:{strings:false,wasm:false}}));
for(const [i,item] of payload.entries()){
  const [name,labels,label,parts]=tests[i];
  assert.equal(item.name,name);
  assert.ok(item.unchanged);
  assert.ok(item.row.includes('>'+label+'</span>'),item.row);
  assert(!item.row.includes('pill green'));
  assert.match(item.note,/Quote checks do not authorize a trade[.]/);
  assert.doesNotMatch(item.note+item.detail,/FAKE|[Rr]etry|[Tt]rade approved|[Rr]eady to trade/);
  for(const piece of parts){
    assert.ok(item.note.includes(piece),item.note);
    assert.ok(item.detail.includes(piece),item.detail);
  }
  if(labels.includes(risk))assert.ok(item.detail.includes('Price impact 1.04% exceeded the 1% cap.'));
  if(labels.includes(long))assert.ok(item.detail.includes('Price impact 1.000000000000000001% exceeded the 1% cap.'));
}
process.stdout.write(JSON.stringify(payload));
