const {readFileSync}=require("node:fs");
const {resolve}=require("node:path");
const {createHash}=require("node:crypto");
const assert=require("node:assert/strict");
function checker(name,expected) {
  const path=resolve(__dirname,name);
  assert.equal(createHash("sha256").update(readFileSync(path)).digest("hex"),expected);
  return require(path);
}
const old=checker("../first/timing.cjs","c5cdbe3c3ec80d59b811ec88b6d22b0f9cb2f3e0ca67754c358e547864ef1309");
const updated=checker("../timing.cjs","9ee19e57fa62f6ebdfd684d82d7aae1d34096dc96e9c1444572ac0c26abe63a0");
for(const variation of ["positive","blank","contradictory","extra_ack","extra_cutoff","extra_top","extra_fault"]) {
  const id={policy:"strength-pool-v1",run:variation==="blank"?" ":"test",candidate:"a",clock:"unit",cycle:4};
  const d={...id,reference:false,faults:0,cutoff:{tick:2,seq:13},
    ballots:old.roles.map((role,i)=>({...id,role,vote:"YES",received:{tick:1,seq:i+1}}))};
  if(variation==="contradictory")d.ballots[4].reference=true;
  if(variation==="extra_ack")d.ballots[2].received.failure=true;
  if(variation==="extra_cutoff")d.cutoff.run="unexpected";
  if(variation==="extra_top")d.mixed=true;
  if(variation==="extra_fault")d.ballots[6].faults=1;
  assert.equal(old.audit(d).full,"pattern_only");
  const first=updated.audit(d);
  assert.equal(first.full,variation==="positive"?"pattern_only":"unverifiable");
  assert.equal(first.tenth,variation==="positive"?"on_time":"unverifiable");
}
console.log("Initial and revised synthetic packets reproduced. Six malformed inputs now held, one positive unchanged.");
