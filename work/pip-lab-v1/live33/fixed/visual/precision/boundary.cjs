'use strict';
// Distinguish a failure preparing a reader from an attempted check.
const assert=require('node:assert/strict');
const path=require('node:path');
const {render}=require('./routes.cjs');
const first=path.resolve(__dirname,'../initial/stage/dashboard/web/app.js');
const stage=path.resolve(__dirname,'../stage/dashboard/web/app.js');
const now=1800000000,cycle=10,at=now-10;
// Trial02 core/pipeline.py 289,497–506,537–538,866.
const skip=[
  'Quote skipped · route preparation unavailable',
  'Quote skipped after a failed safety check',
  'Quote skipped · no verified recent independent sale',
  'Quote skipped · account is unavailable or full',
  'Quote deferred · required Sniper chart check failed',
  'Quote deferred · Smart Money, Dev Check and Volume Flow cannot pass',
  'Quote deferred · at least three independent checks cannot pass',
  'Quote skipped · public reader unavailable'
];
const reading='Indicative route unavailable';
const full='entry unsupported route split';
const checks=['not checked','Jupiter USD 1e-20','Jupiter USD 1e+10','no Jupiter USD mark','wallet preflight only'];
const cases=[];
function add(id,labels,mark,skipped,states) {
  const requested=labels.length-skipped;
  const rows=labels.map(quote_status=>({quote_coverage:false,quote_status,quote_check:mark}));
  const status={cycle,at,sources:{Jupiter:'2/3 USD marks'},risk_outage:false,
    quote_monitor:{cycle,at,skipped,requested,complete:0,failed:requested,fresh_until:0}};
  cases.push({id,input:{status,rows,current:true,now},states});
}
for(const [i,mark] of checks.entries()) {
  for(const [j,reason] of skip.entries())
    add('skip-'+j+'-mark-'+i,[reason],mark,1,[j>=4&&j<=6?'Deferred':'Skipped']);
  add('reading-'+i,[reading],mark,0,['Unavailable']);
  add('after-prepare-'+i,[skip[0],reading],mark,1,['Skipped','Unavailable']);
  add('split-prepare-'+i,[full,skip[0]],mark,1,['Unsupported','Skipped']);
}
function evaluate(file) {
  const {sha256,results}=render(file,cases.map(x=>x.input));
  const failures=[];
  cases.forEach(({id,input,states:expected},i)=>{
    const {info,states,chip,monitor,detail,rowDetails,shown,reported,verified}=results[i];
    const n=input.rows.length,{skipped,requested}=input.status.quote_monitor;
    try {
      assert.deepEqual(states,expected,'row labels');
      assert.deepEqual([info.count,shown,reported,verified],[0,0,0,0]);
      assert.ok(chip.includes('class="sourceCount">0/'+n+'</span>'));
      assert.ok(detail.includes('<dt>Complete reviews</dt><dd>0 of '+n+'</dd>'));
      assert.ok(monitor.includes(info.note)&&detail.includes(info.note));
      assert.doesNotMatch(info.note,/counts do not match|details conflict|expired|[Pp]rice impact/);
      assert.ok(info.note.includes(requested+' of '+n+(n===1?' candidate':' candidates')+' sent for quote checks.'));
      assert.equal(+(info.note.match(/\b(\d+) failed\./)?.[1]||0),requested);
      assert.equal(+(info.note.match(/\b(\d+) skipped\b/)?.[1]||0),skipped);
      if(!requested)assert.equal(info.label,'Skipped');
      if(expected.includes('Unavailable'))assert.ok(rowDetails.includes('<strong>Unavailable</strong>'));
      if(expected.includes('Unsupported'))assert.match(info.note,/Buy route refused\. Unsupported split/);
      else assert.doesNotMatch(info.note,/route refused|unsupported split/i);
    }catch(err){failures.push({id,states,expected,note:info.note,error:err.message});}
  });
  console.log(JSON.stringify({sha256,cases:cases.length,failed:failures.length,
    prepare:results[0].info.note,reading:results[8].info.note,combined:results[9].info.note}));
  if(failures.length){console.error(JSON.stringify(failures.slice(0,4),null,2));process.exitCode=1;}
}
evaluate(first);
evaluate(process.argv[2]?path.resolve(process.argv[2]):stage);
