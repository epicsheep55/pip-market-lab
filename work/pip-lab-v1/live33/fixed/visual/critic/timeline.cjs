'use strict';
const assert=require('node:assert/strict');
const {helpers,baseline,evaluate,now,pair,risky,historic,fail,entry,exit,aged,skipped}=require('./fixture.cjs');

// A later failed candidate cannot extend the first pair. The server's latest
// deadline covers recorded pairs only, including equality at the boundary.
function timeline(source) {
  const h=helpers(source);
  const marks=/Latest pair (?:expires now|expiry still ahead)/i;
  let n=0;
  function rowset(rows,opts={}) {
    const info=evaluate(h,rows,opts);
    n++;
    assert.doesNotMatch(info.note,/ready to|trade approved|trading authorized|trade permitted|execute|retry|fallback|try again/i);
    return info;
  }
  for(const route of [entry,exit]) {
    for(const rows of [[pair,fail(route)],[fail(route),pair],[fail(route),pair,fail(skipped)]]) {
      let result=rowset(rows,{monitor:{fresh_until:now-.125}});
      assert.equal(result.count,1);
      assert.equal(result.verified,1);
      assert.equal(result.label,'Expired');
      assert.match(result.note,/All recorded pairs expired/);
      assert.doesNotMatch(result.note,marks);
      result=rowset(rows,{monitor:{fresh_until:now}});
      assert.match(result.note,/Latest pair expires now/);
      assert.doesNotMatch(result.note,/expiry still ahead|All recorded pairs expired/);
      result=rowset(rows,{monitor:{fresh_until:now+.125}});
      assert.equal(result.label,'Partial');
      assert.match(result.note,/Latest pair expiry still ahead/);
      assert.doesNotMatch(result.note,/All recorded pairs expired/);
      for(const opts of [
        {current:false},{legacy:true},{status:{risk_outage:true}},
        {monitor:{cycle:6}},{monitor:{at:now-11}},{monitor:{fresh_until:now+51}},
        {monitor:{failed:0}},{monitor:{complete:2}},{monitor:{requested:'2'}}
      ]) {
        const x=rowset(rows,opts);
        assert.doesNotMatch(x.note,marks);
        if(opts.monitor) assert.equal(x.label,'Unverified');
        if(opts.current===false) assert.equal(x.label,'Earlier scan');
        if(opts.status) assert.match(x.note,/Entries blocked/);
      }
      const flagged=rowset([...rows,risky]);
      assert.equal(flagged.label,'Risk flag');
      assert.equal(flagged.verified,2);
      assert.match(flagged.note,/impact over 1%/i);
      assert.doesNotMatch(flagged.note,marks);
    }
    const historical=rowset([historic,fail(route)],{legacy:true});
    assert.deepEqual([historical.reported,historical.verified,historical.count],[1,0,0]);
    assert.equal(historical.label,'Unverified');
    assert.doesNotMatch(historical.note,marks);
    const blank=rowset([{...pair,quote_check:''},fail(route)]);
    const missing={...pair};
    delete missing.quote_check;
    const filtered=rowset([pair,missing,fail(route)]);
    for(const [x,count] of [[blank,1],[filtered,2]]) {
      assert.equal(x.count,count);
      assert.match(x.note,/Current validity unknown/);
      assert.doesNotMatch(x.note,marks);
    }
    const conflict=rowset([{...pair,quote_status:route}]);
    assert.deepEqual([conflict.label,conflict.verified,conflict.reported],['Unverified',0,0]);
    const noPair=rowset([fail(aged),fail(route)]);
    assert.equal(noPair.verified,0);
    assert.doesNotMatch(noPair.note,/recorded pairs expired|two-way quote at review|expiry still ahead/);
  }
  return n;
}
module.exports={timeline};
if(require.main===module) console.log('PASS preserved historical and timing checks',timeline(baseline()));
