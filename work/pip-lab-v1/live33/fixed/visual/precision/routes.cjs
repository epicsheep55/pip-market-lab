'use strict';
// Synthetic public labels and inert JavaScript definitions only. No running app.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {createHash} = require('node:crypto');
const trial = path.resolve(__dirname,'../../../operator/trial02/dashboard/web/app.js');
const now=1800000000, at=now-10, cycle=37;
const failed = status=>({quote_status:status,quote_coverage:false});
const pair = {quote_status:'Two-way quote checked', quote_coverage:true,
  quote_check:'Jupiter · 0.50 → 0.480000 USDC min, before network costs · Highest impact 0.250%'};
const skip=failed('Quote skipped after a failed safety check');
const impact=failed('Impact 1.001% exceeds the 1% cap on entry · exit quote skipped');
const buy=failed('entry unsupported route split'), sell=failed('exit unsupported route split');
const cases=[];
function add(id,rows,label,{change=label,complete=0,skipped=0,
    expiry=complete?now+25:0,current=true,legacy=false,bad=false,
    words=[],avoid=[],split='',state='',next=state}={}) {
  const requested=rows.length-skipped;
  const status={cycle,at,risk_outage:false,sources:{Jupiter:'3/3 USD marks',RugCheck:'1/1 reports'}};
  if(!legacy)status.quote_monitor={cycle,at,skipped,requested,complete,failed:requested-complete,fresh_until:expiry};
  cases.push({id,rows,status,now,current,label,change,complete,skipped,legacy,bad,words,avoid,split,state,next});
}
for(const [leg,side] of [['entry','Buy'],['exit','Sell']]) {
  const reason=leg+' unsupported route split';
  const opts={change:'Unsupported',split:side,state:'Refused',next:'Unsupported',
    avoid:[side==='Buy'?'Sell route':'Buy route']};
  add(leg+'-split',[failed(reason)],'Refused',opts);
  for(const [key,check] of Object.entries({mark:'Jupiter USD 0.001',unchecked:'not checked',
      unmarked:'',preflight:'wallet preflight only', noMark:'no Jupiter USD mark',
      small:'Jupiter USD 1.234567e-07',large:'Jupiter USD 1.234567e+08'})) {
    add(leg+'-'+key,[{...failed(reason),quote_check:check}],'Refused',opts);
  }
  add(leg+'-fallback',[{quote_coverage:false,quote_check:reason}],'Refused',{...opts,legacy:true});
  for(const [key,phrase] of Object.entries({intermediate:'unsupported intermediate asset',
      bridge:'unsupported SOL bridge',pool:'route misses audited pool',noRoute:'no supported Jupiter route',
      direct:'expected a direct USDC route'}))
    add(leg+'-'+key,[failed(leg+' '+phrase)],key==='direct'?'Unverified':'Refused',{change:'Unsupported'});
  add(leg+'-http',[failed(leg+' no public Jupiter quote (HTTP 400)')],'Refused',
    {words:[side+' route refused.'],state:'Refused'});
  for(const [key,phrase] of Object.entries({preview:'unsupported or inconsistent route preview',
      near:'unsupported route splitter',extra:'unsupported route split extra',
      spaced:'unsupported  route split'}))
    add(leg+'-'+key,[failed(leg+' '+phrase)],'Refused',{change:''});
  for(const [key,phrase] of Object.entries({ambiguous:'missing or unsupported route',
      partial:'partial or inconsistent route',malformed:'malformed quote',
      inconsistent:'inconsistent route output',missingPrice:'preview missing verified units or USD prices'}))
    add(leg+'-'+key,[failed(leg+' '+phrase)],'Unverified',{change:''});
  add(leg+'-risk',[failed(leg+' unsupported intermediate asset · Impact 1.25% exceeds the 1% cap')],
      'Risk flag',{words:['Price impact over 1%.'],state:'Risk flag'});
  add(leg+'-timeout',[failed(leg+' quote timed out')],'Unverified',
      {words:['Quote service unavailable or delayed.'],state:'Unavailable',change:''});
  add(leg+'-expired',[failed((leg==='entry'?'Entry':'Exit')+' quote expired or missing')],
      'Unverified',{words:['expired or missing'],state:'Expired or missing',change:'Expired or missing',avoid:['All recorded pairs expired.']});
}
add('missing',[failed('Missing full entry and exit quotes')],'Unverified',{change:'No pair'});
add('absent',[],'No reviews',{words:['No candidates. No quotes requested.']});
add('no-data',[],'No reviews',{legacy:true,words:['Quote check count unavailable.']});
add('no-status',[{quote_coverage:false}],'Unverified',{legacy:true,state:'Missing evidence'});
add('unscoped',[failed('unsupported venue or quote asset')],'Unverified',{change:''});
add('skipped',[skip],'Skipped',{skipped:1,words:['1 skipped after a safety check failed.'],state:'Skipped'});
add('recency',[failed('Quote skipped · no verified recent independent sale')],'Skipped',{skipped:1});
add('deferred',[failed('Quote deferred · required Sniper chart check failed')],'Skipped',
    {skipped:1,words:['Pricing deferred.'],state:'Deferred'});
add('impact',[impact],'Risk flag',{words:['Price impact over 1%.'],avoid:['1 skipped'],state:'Risk flag'});
add('round-trip',[failed('exit expired round trip')],'Unverified',{change:'Expired'});
add('market-expired',[failed('entry expired market evidence')],'Unverified',{change:''});
add('aged-pair',[pair],'Expired',{complete:1,expiry:now-1,words:['All recorded pairs expired.']});
add('at-expiry',[pair],'At review',{complete:1,expiry:now,words:['Latest pair expires now.']});
add('valid-pair',[pair],'At review',{complete:1,words:['Latest pair expiry still ahead.']});
add('covered-conflict',[{...buy,quote_coverage:true}],'Unverified',
    {bad:true,words:['Quote counts do not match this scan.'],state:'Unverified'});
add('status-first',[{...skip,quote_check:buy.quote_status}],'Skipped',
    {skipped:1,state:'Skipped',change:'Unverified',next:'Unverified'});
add('status-first-http',[{...failed('entry no public Jupiter quote (HTTP 400)'),quote_check:buy.quote_status}],
    'Refused',{state:'Refused',change:'Unverified',next:'Unverified'});
add('legacy',[buy],'Refused',{legacy:true,words:['Quote check count unavailable.'],split:'Buy',change:'Unsupported'});
add('earlier',[sell],'Earlier scan',{current:false,words:['Earlier scan.'],split:'Sell'});
add('both',[buy,sell],'Refused',{split:'Buy Sell',change:'Unsupported'});
add('repeated',[buy,buy],'Refused',{split:'Buy',change:'Unsupported'});
add('mixed',[buy,skip,pair,impact,failed('exit quote timed out'),failed('exit expired round trip')],
    'Partial',{skipped:1,complete:1,split:'Buy',words:['Price impact over 1%.',
      'Quote service unavailable or delayed.','1 two-way quote at review.']});
add('mixed-refusals',[buy,failed('entry route misses audited pool'),failed('exit no public Jupiter quote (HTTP 400)')],
    'Refused',{split:'Buy',words:['Sell route refused.'],change:''});
function probe() {
  const src=inputFor('SNIPER_EXEC');
  return JSON.stringify(JSON.parse(payload).map(f=>{
    Date.now=()=>f.now*1000;
    currentView='checks';
    hasConnection=f.current;
    supervisor={state:'running',at:f.now,worker_pid:1,run_id:'fixture'};
    statusData={...f.status,pid:1,run_id:'fixture',paper:false,portfolio:{risk_mode:'fixed'},
      limits:fixed,scans:f.rows.map((r,i)=>({...r,symbol:'ROW'+i,mint:'fixture'+i,cycle:f.status.cycle,
        source:'live',votes:[],vetoes:[],faults:[],yes:0}))};
    const info=quoteReviewInfo(f.status,f.rows,f.current,f.now);
    const states=f.rows.map(row=>evidenceFor(src,row,f.current).state);
    drawChecks();
    openSource('quote');
    const card=$('evidenceChecks').innerHTML,detail=$('modalBody').innerHTML;
    const chip=card.match(/<button class="sourceRow" data-evidence="quote">.*?<\/button>/)?.[0];
    const monitor=card.match(/<p id="quoteMonitor">.*?<\/p>/)?.[0];
    const rowDetails=detail.split('<h3>Last scan</h3>')[1];
    const review=sourceReview(src);
    const summary=sourceSummary().items.find(item=>item.src.key==='quote');
    return {info,states,after:f,chip,monitor,detail,rowDetails,
      reported:review.count,verified:review.verifiedCount,shown:summary.count};
  }));
}
function screenStub() {
  const elements=new Map();
  return {querySelectorAll:()=>[],getElementById:key=>{
    if(!elements.has(key))elements.set(key,{dataset:{},open:true});
    return elements.get(key);
  }};
}
function render(file,records) {
  const bytes=fs.readFileSync(file),source=bytes.toString('utf8');
  const sha256=createHash('sha256').update(bytes).digest('hex');
  const end=source.indexOf("document.addEventListener('click'");
  assert.ok(end>0,'Event boundary absent');
  const js='const document=('+screenStub.toString()+')();\n'+source.slice(0,end)+
    '\n;('+probe.toString()+')()';
  const results=JSON.parse(new vm.Script(js).runInNewContext({payload:JSON.stringify(records)},
    {timeout:3000,contextCodeGeneration:{strings:false,wasm:false}}));
  return {sha256,results};
}
function evaluate(file,proposal) {
  const {sha256,results}=render(file,cases);
  const byId={},errors=[];
  for(const [i,f] of cases.entries()) {
    const {info,states,after,chip,monitor,detail,rowDetails}=results[i];
    const {count,label,note}=info;
    byId[f.id]=info;
    try {
      assert.deepEqual(after,f,'input mutation');
      assert.equal(count,f.complete,'complete count');
      assert.ok(chip.includes('>'+label+'</span>'),'chip rendered with wrong label');
      assert.ok(chip.includes('class="sourceCount">'+(f.rows.length?count+'/'+f.rows.length:'—')+'</span>'),
        'chip rendered with wrong count');
      assert.ok(monitor.includes(note),'monitor lost the note');
      assert.ok(monitor.includes('Quote checks do not authorize a trade.'),'trade disclaimer');
      assert.ok(detail.includes('<dt>Coverage</dt><dd>'+label+'</dd>'),'modal coverage');
      assert.ok(detail.includes('<dt>Complete reviews</dt><dd>'+count+' of '+f.rows.length+'</dd>'),'modal count');
      assert.ok(detail.includes(note.replace(/Latest pair (?:expiry still ahead|expires now)[.]/,
        'Reopen to recheck expiry.')),'modal stale or inconsistent');
      if(!count)assert.ok(!chip.includes('pill green'),'green with no complete pair');
      const expected=proposal?f.change:f.label,state=proposal?f.next:f.state;
      if(expected)assert.equal(label,expected,'verdict');
      if(state)assert.deepEqual(states,[state],'row state');
      for(const word of f.words)assert.ok(note.includes(word),'omitted '+word);
      for(const word of f.avoid)assert.ok(!note.includes(word),'incorrectly included '+word);
      assert.doesNotMatch(note,/\b(?:approved|ready|tradeable|retry|try again|order placed|all splits)\b/i);
      if(proposal&&f.id.startsWith('status-first'))assert.ok(note.includes('Quote details conflict.'));
      else if(!f.legacy&&!f.bad&&f.rows.length) {
        const n=f.rows.length,requested=n-f.skipped,failure=requested-f.complete;
        assert.ok(note.includes(requested+' of '+n+(n===1?' candidate':' candidates')+
          ' sent for quote checks.'),'candidate count');
        assert.equal(note.match(/\b(\d+) failed\./)?.[1]||'0',String(failure),'failure count');
        assert.equal(note.match(/\b(\d+) skipped\b/)?.[1]||'0',String(f.skipped),'skip count');
      }
      if(proposal&&f.split) {
        assert.match(note,/\bUnsupported split or allocation details\./,'split reason');
        for(const side of f.split.split(' ')) {
          assert.ok(note.includes(side+' route refused.'),'side '+side);
          assert.ok(rowDetails.includes('<strong>Unsupported</strong> · '+side+
            ' route refused. Unsupported split or allocation details.'),'missing per-row reason');
          assert.doesNotMatch(rowDetails,/Jupiter USD \d|no Jupiter USD mark|wallet preflight only|not checked/);
          if(f.rows.length===1)assert.ok(note.includes(side+' route refused. Unsupported split or allocation details.'),'wording');
        }
      } else assert.doesNotMatch(note,/\bsplit\b/i,'false split');
    } catch(e) {errors.push({id:f.id,why:e.message,label,states,note});}
  }
  for(const side of ['entry','exit']) {
    const primary=byId[side+'-split'];
    for(const other of ['pool','bridge','intermediate','http','noRoute','preview']) {
      const same=primary.note===byId[side+'-'+other].note;
      if(same===proposal)errors.push({side,other,same});
    }
  }
  console.log(JSON.stringify({mode:proposal?'proposal':'trial02',sha256,cases:cases.length,
    split:byId['entry-split'].note,http:byId['entry-http'].note,mixed:byId['mixed-refusals'].note,
    failures:errors.length}));
  if(errors.length){console.error(JSON.stringify(errors,null,2));process.exitCode=1;}
}
if(require.main===module) {
  evaluate(trial,false);
  if(process.argv[2])evaluate(path.resolve(process.argv[2]),true);
}
module.exports={render,trial};
