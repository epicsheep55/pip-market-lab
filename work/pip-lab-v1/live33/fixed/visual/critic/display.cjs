'use strict';
// Isolate quote helpers and the evidence modal's text generation, without starting the page.
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const {now}=require('./fixture.cjs');
const sha=s=>require('node:crypto').createHash('sha256').update(s).digest('hex');
const read=p=>fs.readFileSync(path.join(__dirname,p),'utf8');
const STAGE1='fdecf67feb052991987e22d801c19c30f097d25c7fa6c64161572a0b962fa9db';
const stage=()=>read('../stage/dashboard/web/app.js');
function original(){
  const helpers=read('FirstStage.txt'),dialog=read('FirstDialog.txt');
  assert.equal(sha(helpers),'addd4ab7c64c8afc79f939bc7f33c0343e7ef08de165121b6f7474a816380fdc');
  assert.equal(sha(dialog),'7dbf11ef78178f67091823cd06ad0f394ad749d9c6ee55cdf55b362b284cf837');
  return helpers+'\n'+dialog+'\n// function discoveryLinks(\n';
}
function render(source) {
  const clip=(start,end)=>{
    const a=source.indexOf(start),b=source.indexOf(end,a);
    assert.ok(a>=0 && b>a,'Cannot isolate '+start);
    return source.slice(a,b);
  };
  const esc=source.match(/^const esc=.*$/m)[0];
  const grid=source.match(/^function grid\(rows\).+$/m)[0];
  const program=[
    "'use strict';",
    "const Date={now:()=>"+now+"000};",
    "const src={key:'quote',label:'Entry/exit',roles:[],tip:''};",
    "let rows=[],statusData={},online=true,html='';",
    "const inputsFor=()=>[src],inputRows=()=>rows,currentScan=()=>online,connected=()=>online;",
    "const snippet=()=>'', scanRow=snippet, icon=snippet, selectionGuide=snippet, sniperDetails=()=>[];",
    "function modal(title,body){html=body}",
    esc,grid,
    clip('const textValue=','function evidenceHint('),
    clip('function openSource(','function discoveryLinks('),
    "(function display(input,packet,current){rows=input;statusData=packet;online=current;html='';",
    "openSource('quote');return html;})"
  ].join('\n');
  const dialog=vm.runInNewContext(program,Object.create(null),{
    timeout:2000,contextCodeGeneration:{strings:false,wasm:false}
  });
  return (rows,opts={})=>{
    const at=now-10, cycle=7, complete=rows.filter(x=>x.quote_coverage===true).length;
    const skipped=rows.filter(x=>/^Quote (?:skipped|deferred) /.test(x.quote_status)).length;
    const requested=rows.length-skipped;
    const packet={at,cycle,risk_outage:false,sources:{Jupiter:'3/3 USD marks'},...opts.status};
    if(!opts.legacy) packet.quote_monitor={at,cycle,complete,skipped,requested,failed:requested-complete,
      fresh_until:complete?now+20:0,...opts.monitor};
    const before=JSON.stringify([rows,packet]);
    const html=dialog(rows,packet,opts.current??true);
    assert.equal(before,JSON.stringify([rows,packet]));
    assert.match(html,/<dt>Coverage<\/dt>/);
    assert.doesNotMatch(html,/Latest pair expiry still ahead|Latest pair expires now|<script|<img|onerror=/i);
    const parts=html.split('<h3>Last scan</h3>');
    assert.equal(parts.length,2);
    const flatten=s=>s.replace(/<[^>]*>/g,' ').replace(/\s+/g,' ').trim();
    return {summary:flatten(parts[0]),detail:flatten(parts[1].split('<button')[0]),html};
  };
}
module.exports={render,stage,original,STAGE1,sha};
