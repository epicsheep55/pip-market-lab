'use strict';
// Further disproof after the first correction. Keep these separate from the first test set.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {render,stage,sha}=require('./display.cjs');
const {helpers,evaluate,entry,fail}=require('./fixture.cjs');
const second=fs.readFileSync(path.join(__dirname,'SecondStage.txt'),'utf8');
const STAGE2='962a84c3be9454c6f27ca36118bb910367559597907852906efd45347743874d';
assert.equal(sha(second),'e46848fac27a3ff8871d4073b3c9372650b943b074db64709513cb21afc51c8e');

function edges(source) {
  const h=helpers('\n'+source),display=render(source);
  let tried=0;
  const missed=[];
  const inspect=(status,mark='not checked')=>{
    const rows=[fail(status,mark)],x=evaluate(h,rows),view=display(rows);
    assert.equal(x.count,0);
    assert.equal(x.verified,0);
    assert.match(view.summary,/Complete reviews 0 of 1/);
    tried++;
    return {...x,...view};
  };
  const neutral=x=>x.label==='Unverified' && x.states[0]==='Unverified' &&
    !/route refused|impact over|exceeds the 1% cap/i.test(x.html);
  // The standalone impact grammar allows 38 fractional places.
  // A 38th decimal can separate an over-limit value from an exact boundary.
  const first='1.'+'0'.repeat(37)+'1',last='100.'+'0'.repeat(37)+'1';
  assert.equal(Number(first),1);
  assert.equal(Number(last),100);
  const incoming=' on entry · exit quote skipped',outgoing=' on exit';
  for(const [prefix,suffix] of [
    ['entry ',''],['exit ',''],['',incoming],['Jupiter estimate · ',incoming],['Jupiter estimate · ',outgoing]
  ]) {
    for(const [amount,valid] of [
      [first,true],['100.'+'0'.repeat(38),true],['1.01',true],
      ['1.'+'0'.repeat(38),false],[last,false],['1.'+'0'.repeat(38)+'1',false]
    ]) {
      const status=prefix+'Impact '+amount+'% exceeds the 1% cap'+suffix;
      const x=inspect(status);
      const pass=valid?x.label==='Risk flag' && x.states[0]==='Risk flag' && x.detail.includes(amount+'%')
          && /impact over 1%/i.test(x.note):neutral(x);
      if(!pass)missed.push(['standalone precision',status]);
    }
  }
  for(const status of ['entry Impact 1.04% exceeds the 1% cap'+outgoing,
                       'exit Impact 1.04% exceeds the 1% cap'+incoming]) {
    if(!neutral(inspect(status)))missed.push(['contradictory side',status]);
  }
  // The mark source filters to [1e-20,1e10] before formatting with seven significant digits.
  for(const [value,valid] of [
    ['1e-20',true],['1e+10',true],['1.234567e-10',true],['0.0001234567',true],['1234567',true],
    ['9.9999999999999999e-21',false],['10000000000.000000001',false],['3.000000000000000000000000001',false],
    ['1e-21',false],['1e11',false],['0',false],['1e309',false]
  ]) {
    const x=inspect(entry,'Jupiter USD '+value);
    const accepted=x.label==='Unsupported' && /buy route refused/i.test(x.detail);
    if(!(valid?accepted:neutral(x)))missed.push(['quoted mark',value]);
  }
  // A valid combined value must still be legible in the expanded entry.
  for(const leg of ['entry','exit'])for(const reason of [
      'unsupported SOL bridge','unsupported intermediate asset','route misses audited pool'
  ])for(const amount of ['1.000000000000000001','100.000000000000000000']){
    const status=leg+' '+reason+' · Impact '+amount+'% exceeds the 1% cap';
    const x=inspect(status);
    if(!(x.label==='Risk flag' && x.detail.includes(amount+'%') &&
       x.detail.includes((leg==='entry'?'Buy':'Sell')+' route refused.')))missed.push(['exact displayed digits',status]);
  }
  return {tried,missed};
}
function run(){
  const source=stage(),digest=sha(source),retained=edges(second),current=edges(source);
  assert.equal(retained.missed.length,5);
  console.log(JSON.stringify({digest,retained,current}));
  if(digest===STAGE2)assert.deepEqual(retained,current);
  else assert.deepEqual(current.missed,[]);
  return current;
}
module.exports={edges,run};
if(require.main===module)run();
