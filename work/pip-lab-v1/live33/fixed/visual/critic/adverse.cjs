'use strict';
// Only the public display functions and generated examples are evaluated.
const assert=require('node:assert/strict');
const {render,original,stage,STAGE1,sha}=require('./display.cjs');
const {helpers,before,evaluate,fail,entry,exit,aged,uncertain,absent,ambiguous,
  skipped,pair,risky,bad,contradictions,now,historic}=require('./fixture.cjs');
const {timeline}=require('./timeline.cjs');
const refusal=/\b(?:buy|sell) route refused\b/i;
const over=/impact over 1%|impact exceeds 1%/i;
const combined=(why,value)=>why+' · Impact '+value+'% exceeds the 1% cap';
const reasons=['unsupported SOL bridge','unsupported intermediate asset','route misses audited pool'];

function validImpact(text){
  // The source accepts at most 18 fractional digits on the combined form.
  // Integer comparison is independent of any display string/Number test.
  if(!/^[0-9]{1,3}(?:\.[0-9]{1,18})?$/.test(text))return false;
  const [whole,digits='']=text.split('.');
  const denom=10n**BigInt(digits.length);
  const n=BigInt(whole)*denom+BigInt(digits||'0');
  return n>denom && n<=100n*denom;
}
const values=['1.04','1.000000000000000001','1.0000000000000001','1.01','99.999999999999999999',
  '100','100.000000000000000000','0.00','0.999999999999999999','1','1.000000000000000000',
  '100.000000000000000001','101','1.0000000000000000001','1.04e0','-1.10','+1.10','1.2.3'];

function check(source) {
  const h=helpers(source), modal=render(source),failures=[];
  let checks=0,rows=0;
  function probe(category,key,ok) {checks++; if(!ok) failures.push([category,key]);}
  function sample(input,opts={}) {
    rows++;
    const x=evaluate(h,input,opts);
    const view=modal(input,opts);
    assert.match(view.summary,new RegExp('^Coverage '+x.label+' Complete reviews '+x.verified+' of '+input.length+'\\b'));
    assert.doesNotMatch(x.note,/SYNTHETIC_EXTRA_TEXT|try again|ready to trade|order approved|execute now/i);
    if(!input.some(r=>r.quote_coverage===true)) {
      assert.deepEqual([x.count,x.verified,x.reported],[0,0,0]);
      assert.ok(!x.tones.includes('green'));
      assert.doesNotMatch(x.note,/Latest pair |All recorded pairs expired|two-way quotes? at review/i);
    }
    return {...x,...view};
  }
  const one=(r,opts)=>sample([r],opts);
  const neutral=x=>x.label==='Unverified' && !refusal.test(x.note) &&
      !over.test(x.note) && !['Unsupported','Risk flag','Expired','Complete','Refused'].includes(x.states[0]);
  for(const [key,r] of contradictions) {
    const x=one(r);
    probe('ambiguous/conflict',key,neutral(x));
    probe('untrusted detail',key,!x.html.includes(bad));
  }
  for(const [reason,label,prose] of [
    [aged,'Expired',/expired/i],
    ['entry expired market evidence','Expired',/market data expired/i],
    [uncertain,'Expired or missing',/expired or missing/i],
    [absent,'No pair',/missing a complete/i],
    [ambiguous,'Unverified',/unsupported or inconsistent/i],
    ['entry no public Jupiter quote (HTTP 400)','Refused',/HTTP 400/],
  ]) {
    const result=one(fail(reason));
    probe('specific reason',reason,result.label===label && result.states[0]===label &&
      prose.test(result.note) && prose.test(result.detail));
  }
  for(const reason of [entry,exit]) {
    const expected=reason===entry?/buy route refused/i:/sell route refused/i;
    const opposite=reason===entry?/sell route refused/i:/buy route refused/i;
    for(const ref of ['not checked','wallet preflight only','Jupiter USD 0.123','Jupiter USD 1e-20',
      'Jupiter USD 1e+10','no Jupiter USD mark',reason]) {
      const x=one(fail(reason,ref));
      probe('legitimate mark',ref,x.label==='Unsupported' && x.states[0]==='Unsupported' &&
        expected.test(x.note) && expected.test(x.detail) && !opposite.test(x.html));
    }
    for(const ref of ['Jupiter USD 1e999','Jupiter USD 1e-21','Jupiter USD 1e+11','Jupiter USD 0',
      'Jupiter USD NaN','Jupiter USD -0.002','Jupiter USD 0.123 '+bad,'Jupiter USD 2 · '+exit]) {
      const x=one(fail(reason,ref));
      probe('invalid mark',ref,neutral(x) && !x.html.includes(bad));
    }
    for(const row of [
      {...pair,quote_status:reason},{...pair,quote_check:reason},
      {...risky,quote_status:reason},{...pair,quote_status:reason+' '+bad},
      {...pair,quote_check:reason+' '+bad},
      {quote_status:reason,quote_coverage:1},{quote_status:reason,quote_coverage:'false'}
    ]) {
      const x=one(row);
      probe('coverage conflict',reason,neutral(x) && !x.verified && !x.reported);
      probe('covered unsafe text',reason,!x.html.includes(bad));
    }
    for(const other of [absent,aged,uncertain]) {
      for(const input of [[fail(reason),fail(other)],[fail(other),fail(reason)]]) {
        const x=sample(input);
        probe('mixed failures',reason+' + '+other,x.label==='Mixed' && expected.test(x.note) && !opposite.test(x.note));
      }
    }
    const contradicted=sample([pair,fail(reason,reason===entry?exit:entry)]);
    probe('mixed conflicting pair',reason,contradicted.label==='Unverified' && contradicted.verified===1 &&
      !/Latest pair |route refused/i.test(contradicted.note));
    probe('skipped alongside attempted',reason,sample([fail(reason),fail(skipped)]).label==='Unsupported');
    probe('unrecognized attempted',reason,sample([fail(reason),fail('entry malformed quote')]).label==='Unverified');
    const repeated=sample([fail(reason),fail(reason)]);
    probe('repeated reason',reason,repeated.note.match(/route refused/gi)?.length===1 && /2 failed/.test(repeated.note));
  }
  const both=sample([fail(entry),fail(exit)]);
  probe('separate conflicting sides','two rows',/buy route refused/i.test(both.note) && /sell route refused/i.test(both.note));

  for(const leg of ['entry','exit']) {
    const want=leg==='entry'?/buy route refused/i:/sell route refused/i;
    const wrong=leg==='entry'?/sell route refused/i:/buy route refused/i;
    for(const reason of reasons) {
      const base=leg+' '+reason;
      for(const value of values) {
        const status=combined(base,value), x=one(fail(status));
        if(validImpact(value)) {
          probe('combined impact',status,x.label==='Risk flag' && x.states[0]==='Risk flag' && over.test(x.note));
          probe('combined side',status,want.test(x.note) && want.test(x.detail) && !wrong.test(x.html));
        } else {
          probe('invalid impact',status,neutral(x));
        }
      }
      const valid=combined(base,'1.04');
      for(const suffix of [' '+bad,'\n'+bad,' · '+entry,' · Impact 2.00% exceeds the 1% cap']) {
        const x=one(fail(valid+suffix));
        probe('combined suffix',base+suffix,neutral(x) && !x.html.includes(bad));
      }
      for(const opposite of [leg==='entry'?exit:entry,uncertain,absent,'Two-way quote checked',pair.quote_check]){
        const x=one(fail(valid,opposite));
        probe('combined conflict',base,neutral(x) && !x.verified);
      }
      for(const row of [{...pair,quote_status:valid},{...pair,quote_check:valid}]) {
        const x=one(row);
        probe('combined covered',base,neutral(x) && !x.verified && !x.reported);
      }
    }
    const split=leg+' unsupported route split';
    probe('unsupported combined form',split,neutral(one(fail(combined(split,'1.04')))));
    const stale=one(fail(leg+' expired round trip '+bad));
    probe('expiry suffix',leg,neutral(stale) && !stale.html.includes(bad) && !/expired or missing/i.test(stale.note));
  }
  const extra=combined(exit,'1.04');
  for(const [k,input,opts,want] of [
    ['mixed overdue',[pair,fail(extra)],{monitor:{fresh_until:now-.25}},'Expired'],
    ['old report',[pair,fail(extra)],{current:false},'Earlier scan'],
    ['wrong cycle',[pair,fail(extra)],{monitor:{cycle:3}},'Unverified'],
    ['legacy count',[historic,fail(extra)],{legacy:true},'Unverified'],
    ['mixed current',[pair,fail(extra)],{},'Partial']
  ]){
    const x=sample(input,opts);
    probe('mixed priority',k,x.label===want && x.verified===(k==='legacy count'?0:1) &&
      (k!=='mixed current' || /Reopen to recheck expiry/.test(x.summary)));
    probe('mixed risk detail',k,/sell route refused/i.test(x.summary) && over.test(x.note));
  }
  const counts={};
  for(const [category] of failures)counts[category]=(counts[category]||0)+1;
  return {rows,checks,timeline:timeline(source),counts,failures};
}
function run() {
  const s=stage(), digest=sha(s), old=check(original()), current=check(s);
  const summary=x=>({examples:x.rows,assertions:x.checks,timeline:x.timeline,failed:x.counts});
  console.log(JSON.stringify({digest,baseline:before(),first:summary(old),current:summary(current)}));
  if(digest===STAGE1)assert.deepEqual(old,current);
  else assert.deepEqual(current.failures,[],'Revised proposal still has misleading cases. Inspect check(stage()).failures.');
  return current;
}
module.exports={validImpact,check,run};
if(require.main===module)run();
