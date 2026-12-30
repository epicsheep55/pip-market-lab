'use strict';
// Isolated Checks render. No navigation, network, timers, browser, or application startup.
const vm=require('node:vm'),assert=require('node:assert/strict');
const input=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
const result={renders:0,examples:[]};
for(const client of ['old','trial']){
 const source=input[client],lines=source.split('\n');
 const line=p=>{const match=lines.find(x=>x.startsWith(p));assert(match,p);return match};
 const part=(a,b)=>{const start=source.indexOf(a),end=source.indexOf(b,start+a.length);assert(start>=0&&end>start,a);return source.slice(start,end)};
 const fragment=[line('const esc='),line('function grid('),part('const inputs=[','const inputsFor='),
   part('const textValue=','function telegramConnections('),part('function sourceSummary()','function openSource('),
   'const roleLabel=x=>x, inputsFor=()=>[inputs.find(x=>x.key==="quote")], inputRows=()=>rows, usesStrength=()=>true, icon=()=>"", $=k=>nodes[k];',
   'function show(){const feeds=statusData.sources||{},cast=12;',
   part('  const summary=sourceSummary();\n  const screened=inputRows()', "  const signal=(statusData.run_id||''"),
   'return nodes.evidenceChecks.innerHTML;}'].join('\n');
 const ctx=vm.createContext({},{codeGeneration:{strings:false,wasm:false}});
 vm.runInContext(fragment,ctx,{timeout:600});
 const seen=new Map();
 for(const f of input.checks){
   const {id,mode,status:statusData,rows,current,now}=f;
   const prior=JSON.stringify(f);
   Object.assign(ctx,{Date:{now:()=>now*1000},statusData,rows,current,nodes:{coverageCaption:{},evidenceChecks:{dataset:{}}}});
   const html=vm.runInContext('show()',ctx,{timeout:600});
   assert.equal(JSON.stringify(f),prior);
   const [,tone,label]=html.match(/class="pill ([^"]+)">([^<]+)<\/span>/);
   const note=html.match(/<p id="quoteMonitor">(.+?)<\/p>/)?.[1]||'';
   const timeout=html.match(/[1-6] connection timeouts?/)?.[0]||'';
   if(mode==='old_api')seen.set(id,html);
   if(mode==='old_scan'||client==='old')assert.equal(html,seen.get(id));
   if(client==='old'){
     assert(!note&&!timeout);
     if(id==='expired_buy_only')assert.equal(label,'Complete');
   }else{
     assert.notEqual(tone,'green');
     assert.match(note,/Quote checks do not authorize a trade/);
     assert.equal(timeout,statusData.sources['RugCheck detail']||'');
     if(mode!=='trial'){
       assert.doesNotMatch(note,/sent for quote checks|Latest pair|All recorded pairs expired/);
       if(rows.some(x=>x.quote_coverage))assert.match(note,/Quote check count unavailable.*Current validity unknown/);
     }
     if(id==='risk_triple'){
       assert.equal(label,'Skipped');
       assert.match(note,/Risk data missing. Entries blocked. Wait for fresh RugCheck reports/);
       assert.match(note,mode==='trial'?/0 of 3 candidates sent for quote checks/:/No quotes requested/);
       assert.match(note,/3 skipped after a safety check failed/);
     }
     if(id==='expired_buy_only')assert.equal(label,mode==='trial'?'Expired':'At review');
     if(id==='sell_refused')assert.equal(label,'Refused');
     if(id==='older_scan')assert.equal(label,'Earlier scan');
     if(id==='covered_risk_outage'||id==='older_scan')assert.doesNotMatch(note,/Latest pair expiry still ahead/);
   }
   result.renders++;
   if(['expired_buy_only','risk_triple'].includes(id)&&['trial','old_api'].includes(mode))
     result.examples.push({client,mode,id,label,tone,timeout,note:note.replace(/<[^>]+>/g,'')});
 }
}
assert.equal(result.renders,136);
process.stdout.write(JSON.stringify(result));
