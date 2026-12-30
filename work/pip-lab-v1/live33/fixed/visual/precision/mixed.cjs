'use strict';
// Render real Checks + quote evidence in an inert context. Synthetic data only.
const assert=require('node:assert/strict');
const path=require('node:path');
const {render}=require('./routes.cjs');
const first=path.resolve(__dirname,'../initial/stage/dashboard/web/app.js');
const initialHash='fdecf67feb052991987e22d801c19c30f097d25c7fa6c64161572a0b962fa9db';
const records=[];
const price='Jupiter USD 0.001';
const now=1800000000;
const descriptions={
  split:['unsupported route split',/split or allocation details/i],
  pool:['route misses audited pool',/audited pool/i],
  bridge:['unsupported SOL bridge',/\bSOL\b/],
  other:['unsupported intermediate asset',/intermediate (?:asset|token)/i],
  http:['no public Jupiter quote (HTTP 400)',/HTTP 400/]
};
function route(side,key,pct='',check=price){
  const leg=side==='Buy'?'entry':'exit', reason=descriptions[key][0];
  let raw=leg+' '+reason;
  if(pct)raw+=' · Impact '+pct+'% exceeds the 1% cap';
  const data=check===null?{quote_coverage:false,quote_check:raw}:
    {quote_coverage:false,quote_status:raw,quote_check:check};
  return {side,key,pct,data,state:pct?'Risk flag':key==='http'?'Refused':'Unsupported'};
}
function pair(over=false) {
  const data={quote_coverage:true,quote_status:'Two-way quote checked',quote_check:
    'Jupiter · 0.50 → 0.480000 USDC min, before network costs · Highest impact '+(over?'above 1':'1.000')+'%'};
  return {state:over?'Risk flag':'At review',data,complete:1};
}
const skip={state:'Skipped',skipped:1,data:{quote_coverage:false,
  quote_status:'Quote skipped after a failed safety check',quote_check:'no Jupiter USD mark'}};
const historic={state:'Unverified',bare:1,data:{quote_coverage:true}};
const impact={state:'Risk flag',data:{quote_coverage:false,
  quote_status:'Impact 1.001% exceeds the 1% cap on entry · exit quote skipped',quote_check:'not checked'}};
const buy=route('Buy','split'), sell=route('Sell','split');
function add(id,items,label,{legacy=false,current=true,expired=false}={}) {
  const n=items.length, count=k=>items.filter(x=>x[k]).length;
  const complete=count('complete'),bare=count('bare'),skipped=count('skipped'),failed=n-skipped-complete;
  const status={cycle:9,at:now-10,sources:{Jupiter:(n+2)+'/'+(n+2)+' USD marks',
    RugCheck:n+'/'+n+' reports'},risk_outage:false};
  if(!legacy)status.quote_monitor={cycle:status.cycle,at:status.at,complete,failed,requested:n-skipped,
    skipped,fresh_until:complete?(expired?now-1:now+28):0};
  records.push({id,items,expected:{label,complete,bare,skipped,failed,legacy,expired},
    input:{rows:items.map(x=>x.data),current,now,status}});
}
for(const side of ['Buy','Sell']) {
  const other=side==='Buy'?'Sell':'Buy';
  const pool=route(side,'pool'), split=route(side,'split'), http=route(other,'http');
  add(side+'-duplicate',[split,pool,http],'Mixed');
  add(side+'-reordered',[http,pool,split],'Mixed');
  add(side+'-same-reason',[split,split],'Unsupported');
  add(side+'-history',[historic,split],'Unverified',{legacy:true});
  add(side+'-history-with-pair',[split,pair(),historic],'Unverified',{legacy:true});
  add(side+'-earlier',[pair(),split,skip],'Earlier scan',{current:false});
  add(side+'-priced',[split,pair(),skip],'Partial');
  add(side+'-over-limit',[split,pair(true),skip],'Risk flag');
  add(side+'-expired',[split,pair(),skip],'Expired',{expired:true});
  add(side+'-impact-only-exit-skipped',[split,impact,skip],'Risk flag');
  // The 18-place example is a synthetic decimal boundary. Its binary64
  // conversion would erase the difference from 1.0. Preserve the printed value.
  add(side+'-exact-decimal',[route(side,'other','1.000000000000000001'),
    route(side,'other','1.001'),route(other,'bridge','1.25')],'Risk flag');
  for(const key of ['bridge','other','pool']) {
    // Pool + impact is a defensive synthetic input. Only bridge and intermediate
    // asset combinations come from trial02's _BridgeMismatch path.
    for(const [pct,check] of [['1.001',price],['1.25','no Jupiter USD mark'],
        ['1.0000000000000002','Jupiter USD 1.234567e-07'],['100.00',null]])
      add([side,key,pct].join('-'),[route(side,key,pct,check)],'Risk flag',{legacy:check===null});
  }
}
add('both-sides-reversed',[sell,route('Buy','pool'),buy,route('Sell','other')],'Unsupported');
add('two-risk-values',[route('Sell','bridge','1.25'),route('Buy','other','1.001')],'Risk flag');
add('six-rows',[buy,route('Sell','other','1.001'),skip,pair(true),sell,route('Buy','pool')],'Risk flag');
function evaluate(file) {
  const {sha256,results}=render(file,records.map(x=>x.input));
  const original=sha256===initialHash;
  const gaps=[],errors=[];
  for(const [i,f] of records.entries()) {
    const {id,input,items,expected:e}=f, n=items.length;
    const {info,after,chip,monitor,detail,rowDetails,reported,verified,shown}=results[i];
    const {label,note,count}=info;
    try {
      assert.deepEqual(after,input);
      assert.equal(label,e.label,'badge');
      assert.deepEqual([count,verified,shown,reported],[e.complete,e.complete,e.complete,e.complete+e.bare],
        'reported, verified or displayed count');
      assert.ok(chip.includes('class="sourceCount">'+count+'/'+n+'</span>'),'Checks count');
      assert.ok(chip.includes('>'+label+'</span>'),'Checks label');
      assert.ok(!chip.includes('pill green'),'misleading green pill');
      assert.ok(monitor.includes(note)&&monitor.includes('Quote checks do not authorize a trade.'),'Checks note');
      assert.ok(detail.includes('<dt>Coverage</dt><dd>'+label+'</dd>'),'modal badge');
      assert.ok(detail.includes('<dt>Complete reviews</dt><dd>'+count+' of '+n+'</dd>'),'modal count');
      assert.ok(detail.includes(note.replace(/Latest pair (?:expiry still ahead|expires now)\./,
        'Reopen to recheck expiry.')),'modal snapshot');
      assert.ok(note.includes('USD marks are reference prices only.'),'USD marks');
      if(e.legacy)assert.doesNotMatch(note,/\b\d+ of \d+ candidates? sent/);
      else {
        assert.ok(note.includes((n-e.skipped)+' of '+n+(n===1?' candidate':' candidates')+
          ' sent for quote checks.'),'candidate count');
        assert.equal(+(note.match(/\b(\d+) failed\./)?.[1]||0),e.failed,'failure count');
        assert.equal(+(note.match(/\b(\d+) skipped\b/)?.[1]||0),e.skipped,'skip count');
      }
      const rows=Array.from(rowDetails.matchAll(/<b>\$ROW(\d+)<\/b>.*?<\/button><p><strong>(.*?)<\/strong> · (.*?)<\/p>/g));
      assert.equal(rows.length,n,'modal rows');
      for(const [j,x] of items.entries()) {
        const [,idx,state,text]=rows[j];
        assert.equal(+idx,j,'candidate moved');
        assert.equal(state,x.state,'state for row '+j);
        if(x.side) {
          if(x.pct) {
            assert.ok(text.includes(' '+x.pct+'%'),'impact precision on row '+j);
            assert.ok(note.includes('Price impact over 1%.'),'impact warning');
          }
          if(!original||!x.pct) {
            assert.ok(text.includes(x.side+' route refused.'),'modal side for row '+j);
            assert.match(text,descriptions[x.key][1],'modal reason for row '+j);
            assert.doesNotMatch(text,/Jupiter USD|no Jupiter USD mark|not checked|wallet preflight only/i);
          }
        } else if(x.complete) {
          assert.ok(text.includes(x.data.quote_check),'recorded minimum, costs or impact');
        } else if(x===impact)assert.ok(text.includes('1.001%'),'impact-only precision');
      }
      for(const side of ['Buy','Sell']) {
        const assigned=items.filter(x=>x.side===side);
        const actual=note.split(side+' route refused.').length-1;
        const unique=[...new Set(assigned.filter(x=>!x.pct).map(x=>x.key))];
        const expected=original?unique.length:Number(assigned.length>0);
        assert.equal(actual,expected,side+' headings');
        for(const x of assigned)if(!original||!x.pct)assert.match(note,descriptions[x.key][1],side+' reason');
        if(original&&actual>1)gaps.push({id,side,issue:'repeated_heading'});
        if(original&&assigned.some(x=>x.pct&&!descriptions[x.key][1].test(note)))
          gaps.push({id,side,issue:'missing_impact_side'});
      }
      if(e.expired)assert.ok(note.includes('All recorded pairs expired.'));
      if(!input.current||e.expired||label==='Risk flag'||e.legacy)assert.doesNotMatch(note,/Latest pair expiry still ahead/);
      assert.doesNotMatch(note,/\b(?:ready|approved|retry|try again|order placed|all splits)\b/i);
    } catch(error) {
      errors.push({id,error:error.message,note,rows:rowDetails.replace(/<[^>]*>/g,'')});
    }
  }
  console.log(JSON.stringify({sha256,cases:records.length,failed:errors.length,
    repeatedHeadings:gaps.filter(x=>x.issue==='repeated_heading').length,
    missingImpactSides:gaps.filter(x=>x.issue==='missing_impact_side').length,
    sample:results[0].info.note,impact:results[10].info.note}));
  if(errors.length){console.error(JSON.stringify(errors.slice(0,8),null,2));process.exitCode=1;}
}
evaluate(first);
if(process.argv[2])evaluate(path.resolve(process.argv[2]));
