// Invented packets only. No applications, observations, account or publication inputs.
const assert = require("node:assert/strict");
const {audit,roles,mandatory} = require("../timing.cjs");
const required = "RUG_GUARD MACRO_CHIEF MIGRATION LIQUIDITY_WARDEN SNIPER_EXEC POSITION_SIZER EXIT_MANAGER DEV_WATCHER".split(" ");
const names = [...required, "WHALE_TRACKER","X_SENTIMENT","VOLUME_ANALYST","TG_SCANNER"];
assert.deepEqual(new Set(roles), new Set(names));
assert.deepEqual(new Set(mandatory),new Set(required));
const sample = (cut=13, yes=10) => {
  const id={policy:"strength-pool-v1",run:"synthetic",candidate:"example",clock:"unit",cycle:3};
  return {...id,reference:false,faults:0,cutoff:{tick:5,seq:cut},
    ballots:names.map((role,i)=>({...id,role,vote:i<yes?"YES":"NO",
        received:{tick:5,seq:i+1+(i+1>=cut?1:0)}}))};
};
const projected = x=>x.ballots.map(({role,vote})=>({agent:role,vote,confidence:85,reason:"illustration"}));
const before=sample(13), after=sample(10);
assert.deepEqual(projected(before),projected(after));
assert.equal(audit(before).tenth,"on_time");
assert.equal(audit(after).tenth,"late");
const delayedNo = sample(11);
assert.equal(audit(delayedNo).tenth,"on_time");
assert.equal(audit(delayedNo).full,"incomplete_at_cutoff");
for(let mask=0;mask<4096;mask++){
  const d=sample(), allowed=[];
  d.ballots.forEach((v,i)=>{
    v.vote=(mask>>i&1)?"YES":"NO";
    if(v.vote==="YES") allowed.push(v.role);
  });
  d.ballots.reverse();
  const a=audit(d);
  const expected=(mask&3)!==3?"veto":(mask&255)!==255?"mandatory":allowed.length<10?"below_ten":"pattern_only";
  assert.equal(a.full,expected);
  assert.equal(a.tenth,allowed.length>=10?"on_time":"not_reached");
}
for(let cut=1;cut<=13;cut++)for(let yes=0;yes<=12;yes++){
  const d=sample(cut,yes);
  d.ballots.reverse();
  const result=audit(d);
  assert.equal(result.tenth,yes<10?"not_reached":cut>10?"on_time":"late");
  assert.equal(result.on_time_yes,Math.min(cut-1,yes));
  assert.equal(result.complete_on_time,cut===13);
}
const mutations=[
  d=>delete d.ballots[8].received, d=>d.ballots.pop(),
  d=>d.ballots[11].role=names[0],d=>d.ballots[9].received.seq=1,
  d=>d.ballots[9].received.seq=13,d=>d.ballots[9].received.tick=3,
  d=>d.ballots[9].cycle=4,d=>d.ballots[9].candidate="different",
  d=>d.ballots[9].policy="misc",d=>d.ballots[9].run="different",
  d=>d.ballots[9].clock="unrelated",d=>d.ballots[9].received.tick=true,
  d=>d.reference=true,d=>d.faults=1,d=>d.ballots[9].vote="MAYBE",
  d=>d.cutoff.seq=Number.MAX_SAFE_INTEGER+1
];
for(const mutate of mutations) {
  const d=sample();
  mutate(d);
  assert.equal(audit(d).tenth,"unverifiable");
  assert.equal(audit(d).full,"unverifiable");
}
console.log("Synthetic only.", 4096,"ballot combinations,",13*13,"ordering controls,",mutations.length,
            "invalid packets and one indistinguishable projection confirmed.");
