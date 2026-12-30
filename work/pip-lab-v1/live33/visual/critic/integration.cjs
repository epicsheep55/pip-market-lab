'use strict';
// Reverse the staged unified patch independently. No installed file is needed at verification time.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),vm=require('node:vm'),assert=require('node:assert/strict');
const read=p=>fs.readFileSync(path.join(__dirname,p),'utf8');
const sha=x=>crypto.createHash('sha256').update(x).digest('hex');
const stage=read('../stage/dashboard/web/app.js'),diff=read('../app.diff'),stamp=JSON.parse(read('../Stage.json')),helper=read('../quote.js').replaceAll('\r\n','\n');
assert.equal(sha(stage),stamp.staged_sha256);
assert.equal(sha(diff),stamp.patch_sha256);
assert.equal(sha(helper),stamp.helper_sha256);
assert(stage.includes(helper.trimEnd()));
const lines=diff.split('\n'),body=stage.split('\n'),restored=[],edits=[];
assert.equal(lines.shift(),'--- a/dashboard/web/app.js');
assert.equal(lines.shift(),'+++ b/dashboard/web/app.js');
let pos=0,hunks=0;
while(lines.length>1){
 const head=/^@@ -(\d+),(\d+) \+(\d+),(\d+) @@/.exec(lines.shift());assert(head,'unrecognized hunk');
 const [o,on,s,sn]=head.slice(1).map(Number);
 assert(s-1>=pos);restored.push(...body.slice(pos,s-1));pos=s-1;
 assert.equal(restored.length,o-1);
 while(lines.length>1&&!lines[0].startsWith('@@')){
  const row=lines.shift(),type=row[0],text=row.slice(1);
  assert([' ','+','-'].includes(type));
  if(type!=='-')assert.equal(body[pos++],text);
  if(type!=='+')restored.push(text);
  if(type!==' ')edits.push(text);
 }
 assert.equal(pos,s+sn-1);assert.equal(restored.length,o+on-1);hunks++;
}
const original=restored.concat(body.slice(pos)).join('\n');
assert.equal(sha(original),stamp.original_sha256);
assert.equal(stamp.original_sha256,'2c3a426b25c60bef87ed2ea158f7db88dfb07119bd2919e1e63471c81395cc67');
assert.doesNotMatch(edits.join('\n'),/\b(?:fetch|XMLHttpRequest|WebSocket|setInterval|setTimeout|sendBeacon|localStorage|sessionStorage|eval|require)\b|(?:statusData|row|status|m)\.\w+\s*=(?!=)/);
for(const name of ['entryHold','entryStatus','walletMode','workerStatus','refresh']){
 const re=new RegExp('(?:async )?function '+name+'\\([^\\n]*\\{[\\s\\S]*?\\n\\}');
 const a=original.match(re),b=stage.match(re);
 assert(a&&b,'missing function '+name);assert.equal(a[0],b[0],name);
}
function piece(begin,end){
 const start=stage.indexOf(begin),last=stage.indexOf(end,start+begin.length);
 assert(start!==-1&&last>start,begin);return stage.slice(start,last);
}
const functionLine=prefix=>stage.split('\n').find(x=>x.startsWith(prefix));
const script=[functionLine('const esc='),functionLine('function grid('),
 piece('const inputs=[','const inputsFor='),piece('const textValue=','function telegramConnections('),
 piece('function sourceSummary()','function openSource('),
 'const roleLabel=x=>x, inputsFor=()=>[inputs.find(x=>x.key==="quote")], inputRows=()=>rows, usesStrength=()=>true, icon=()=>"", $=k=>nodes[k], connected=()=>online, currentScan=()=>isRecent;',
 'function drawSynthetic(){ const feeds=statusData.sources||{},cast=12;',
 functionLine('  const current=connected()&&currentScan();'),
 piece('  const summary=sourceSummary();\n  const screened=inputRows(),quotes=',"  const signal=(statusData.run_id||''"),
 'return nodes.evidenceChecks.innerHTML; }'].join('\n');
const ctx=vm.createContext({Date:{now:()=>1800000000000}},{codeGeneration:{strings:false,wasm:false}});
vm.runInContext(script,ctx,{timeout:500});
const fixture=JSON.parse(read('FirstFailure.json')),status={at:fixture.at,cycle:fixture.cycle,risk_outage:false,quote_monitor:fixture.quote_monitor};
const row={...fixture.row,quote_check:'Jupiter two-way quote checked'};
let rendered=0;
function show(s,rows,online=true,isRecent=true){
 const snapshot=JSON.stringify([s,rows]);
 Object.assign(ctx,{statusData:s,rows,online,isRecent,nodes:{coverageCaption:{},evidenceChecks:{dataset:{}}}});
 const html=vm.runInContext('drawSynthetic()',ctx,{timeout:500});
 assert.equal(JSON.stringify([s,rows]),snapshot);
 const label=html.match(/class="pill ([^"]+)">([^<]+)<\/span>/);
 const note=html.match(/<p id="quoteMonitor">(.+?)<\/p>/);
 assert(label&&note);assert.notEqual(label[1],'green');assert.doesNotMatch(label[2]+note[1],/approved|ready for review|approved for trading|executable/i);
 assert.match(note[1],/Quote checks do not authorize a trade/);
 if(!online||!isRecent||s.risk_outage===true){
  assert.match(html,/class="caution"><b>12\/12/);
  assert.doesNotMatch(note[1],/Latest pair expiry still ahead/);
 }
 rendered++;return {label:label[2],note:note[1],html};
}
for(const attack of JSON.parse(read('Attacks.json')))show(attack.status,attack.rows,attack.current);
for(const f of fixture.quote_checks)assert.equal(show(status,[{...row,quote_check:f}]).label,'Unverified');
assert.equal(show(status,[row],false).label,'Earlier scan');
assert.equal(show(status,[row],true,false).label,'Earlier scan');
assert.equal(show({},[]).label,'No reviews');
assert.equal(show({risk_outage:true},[{quote_coverage:false,quote_status:'exit quote timed out'}]).label,'Unverified');
assert.match(show({},[row]).note,/Current validity unknown/);
assert.equal(show(status,[row]).label,'At review');
assert.equal(show({...status,risk_outage:true},[row]).label,'At review');
assert.doesNotMatch(show({...status,sources:{'RugCheck detail':'<b>DO_NOT_RENDER</b>'}},[row]).html,/DO_NOT_RENDER/);
// Render the actual grid, not just the helper output, including stale scans.
for (const [reports,detail,allowed] of [
 ['0/1 report','1 connection timeout',true],
 ['0/3 reports','3 connection timeouts',true],
 ['1/3 reports','2 connection timeouts',true],
 ['2/3 reports','2 connection timeouts',false],
 ['3/3 reports','1 connection timeout',false],
 ['0/3 reports','3 connection timeouts <b>UNTRUSTED</b>',false]
]){
 const s={...status,risk_outage:true,sources:{RugCheck:reports,'RugCheck detail':detail}};
 for(const isRecent of [true,false]){
  const z=show(s,[row],true,isRecent);
  const cells=[...z.html.matchAll(/<dt>RugCheck detail<\/dt><dd>([^<]+)<\/dd>/g)].map(x=>x[1]);
  assert.deepEqual(cells,allowed?[detail]:[]);
  assert.match(z.note,/Risk data missing\. Entries blocked/);
  assert.doesNotMatch(z.html,/UNTRUSTED/);
  if(!isRecent)assert.equal(z.label,'Earlier scan');
 }
}
const aged={...status,at:fixture.at-600,quote_monitor:{...status.quote_monitor,at:fixture.at-600,fresh_until:fixture.now-570}};
const earlier=show(aged,[row],true,false);
assert.equal(earlier.label,'Earlier scan');
assert.match(earlier.note,/All recorded pairs expired/);
const wrongTime=show({...status,quote_monitor:aged.quote_monitor},[row]);
assert.equal(wrongTime.label,'Unverified');
assert.doesNotMatch(wrongTime.note,/Latest pair expiry still ahead/);
// Observe the changing card while the detail sheet remains open. The sheet is a snapshot.
const panelCode=[
 'const when=()=> "fixed time", sniperDetails=()=>[], scanRow=()=>"", selectionGuide=()=>"",',
 'book=()=>({}), walletMode=()=>"Watch only", entryStatus=()=>"Swaps off", conversationStarted=false;',
 piece('function openSource(key)','function discoveryLinks('),
 piece('function modal(title,body)','function currentRoleBallot('),
 piece("let lastSession=",'function updateChat(')
].join('\n');
vm.runInContext(panelCode,ctx,{timeout:500});
Object.assign(ctx,{statusData:status,rows:[row],online:true,isRecent:true,
 nodes:{coverageCaption:{},evidenceChecks:{dataset:{}},modalTitle:{},modalBody:{},sheet:{open:false,showModal(){this.open=true;}}}});
const invoke=code=>vm.runInContext(code,ctx,{timeout:500});
invoke('drawSynthetic();syncSession();openSource("quote")');
const opened=ctx.nodes.modalBody.innerHTML;
assert.match(opened,/Snapshot opened.*Reopen to refresh/);
assert.match(opened,/At review/);
assert.match(opened,/Reopen to recheck expiry/);
assert.doesNotMatch(opened,/Latest pair expiry still ahead/);
ctx.statusData={...status,risk_outage:true};
invoke('drawSynthetic();syncSession()');
const blocked=ctx.nodes.evidenceChecks.innerHTML;
assert.match(blocked,/Risk data missing. Entries blocked/);
assert.match(blocked,/class="caution"><b>12\/12/);
assert.match(blocked,/1 two-way quote at review/);
assert.doesNotMatch(blocked,/Latest pair expiry still ahead|class="ready"/);
const held=ctx.nodes.modalBody.innerHTML;
assert(held===opened||held.includes('Entries blocked'));
assert.doesNotMatch(held,/Latest pair expiry still ahead/);
invoke('openSource("quote")');
assert.match(ctx.nodes.modalBody.innerHTML,/Risk data missing. Entries blocked/);
assert.doesNotMatch(ctx.nodes.modalBody.innerHTML,/Latest pair expiry still ahead/);
console.log('Open sheet:',held===opened?'snapshot retained':'new warning visible','| Present-tense expiry in open snapshot:',held.includes('Latest pair expiry still ahead'));
console.log('PASS:',hunks,'diff hunks reversed to pinned original,',rendered,'isolated quote card renderings and one outage transition.');
