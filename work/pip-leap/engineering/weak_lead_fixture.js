"use strict";
// Synthetic unit tests only. No data access, provider calls, trading or production logic.
// Assumptions for this comparison: three equally weighted review slots, rank one
// protected, lowest-ranked unprotected proven block yields only to original rank four.
// Count nominations only. Delivery, cost and eligibility require separate evidence.
// Inputs use synthetic decoded IDs, one trusted revision stream per predicate,
// explicit exclusive expiry, and a frozen roster with distinct issuers.
// Run as a standalone ES2020 script. It prints a summary or throws on failure.
const check = (ok, name) => { if (!ok) throw Error(name); };
const cutoff = 9007199254740992n;
const uint = x => typeof x === "string" && /^(0|[1-9][0-9]{0,19})$/.test(x) &&
  BigInt(x) < 2n ** 64n;
const row = (id, rank) => ({
  id, rank, chain:"X", mint:"m"+id, pool:"p"+id, quote:"Q", program:"V",
  epoch:"1", budget:"provider-1", protected:rank===1, ready:true, evidence:[],
  checks:"unchanged-"+id
});
const batch = () => Array.from("ABCD", (id,i) => row(id,i+1));
const account = a => JSON.stringify([a.chain,a.pool]);
const key = a => JSON.stringify([a.chain,a.mint,a.pool,a.quote,a.program,a.epoch]);
const proof = (a, kind="venue", verdict=true, patch={}) => ({
  kind, verdict, key:key(a), policy:"p1", trusted:true, revision:"1",
  event:String(cutoff-2n), seen:String(cutoff), finalized:String(cutoff),
  until:String(cutoff+1n), ...patch
});
// A positive venue finding means unsupported. A positive issuer finding means
// affirmative lapse. An old observation by itself supplies neither finding.
function branch(a,kind){
  if (!Array.isArray(a.evidence)) return "unknown";
  const seen = [];
  for (const e of a.evidence) {
    if (!e || !uint(e.seen)) return "unknown";
    if (BigInt(e.seen)>cutoff) continue;
    if (e.kind!==kind) continue;
    if (e.key!==key(a) || e.policy!=="p1" || e.trusted!==true ||
        !uint(e.revision)) return "unknown";
    seen.push(e);
  }
  if (!seen.length) return "unknown";
  const newest = seen.reduce((x,y)=> BigInt(x.revision)>BigInt(y.revision)?x:y);
  const byRevision = new Map();
  for(const e of seen) {
    const fact = JSON.stringify([e.verdict,e.event,e.finalized,e.until]);
    const prior = byRevision.get(e.revision);
    if(prior && prior!==fact) return "disputed";
    byRevision.set(e.revision,fact);
  }
  for(const e of seen.filter(x=>x.revision===newest.revision)){
    if (![e.event,e.finalized,e.until].every(uint) || typeof e.verdict!=="boolean" ||
        BigInt(e.event)>BigInt(e.seen) || BigInt(e.event)>BigInt(e.finalized) ||
        BigInt(e.finalized)>cutoff || cutoff>=BigInt(e.until)) return "unknown";
  }
  return newest.verdict ? "block" : "clear";
}
function readyBatch(){
  const x = batch(), d=x[3];
  d.evidence=[proof(d,"venue",false),proof(d,"issuer",false)];
  return x;
}
const labels=["venue","issuer"];
const statuses=a=>labels.map(k=>branch(a,k));
const valid=(a,index)=>a && a.rank===index+1 && uint(a.epoch) &&
  ["id","mint","pool","program","quote","chain","budget","checks"].every(k=>
    typeof a[k]==="string" && /^[A-Za-z0-9-]+$/.test(a[k])) &&
  a.chain==="X" && typeof a.protected==="boolean";
function select(xs) {
  if (!Array.isArray(xs)) return null;
  const ref=Array.from(xs.slice(0,3)), d=xs[3];
  if(ref.length!==3 || !ref.every(valid) || !ref[0].protected ||
      [a=>a.id, account, a=>a.mint].some(f=>new Set(ref.map(f)).size!==3))
    return null;
  // D is precommitted, never cascade to rank five. This toy cohort requires
  // unique issuers. Pool addresses are compared independently of display names.
  const pick=ref.slice();
  const target=[2,1].find(i=>!ref[i].protected && statuses(ref[i]).includes("block"));
  if(target!==undefined && valid(d,3) && d.ready===true &&
      !ref.some(r=>account(r)===account(d)||r.id===d.id||r.mint===d.mint) &&
      statuses(d).every(s=>s==="clear") && d.budget===ref[target].budget)
    pick[target]=d;
  const ledger=arm=>arm.map((a,i)=>[i+1,a.id,a.rank,a.checks,a.budget]);
  return {reference:ledger(ref),guard:ledger(pick)};
}
const ids=arm=>arm.map(v=>v[1]).join("");
// The independent oracle enumerates feasible one-for-one changes, maximizing
// which stronger incumbents remain at their original review locations.
function oracle(b,c,protectedB,ready) {
  let choices=["ABC"];
  if(ready && b && !protectedB)choices.push("ADC");
  if(ready && c)choices.push("ABD");
  const retained=x=>Number(x[1]==="B")*2+Number(x[2]==="C");
  return choices.length===1?"ABC":choices.slice(1).sort((x,y)=>retained(y)-retained(x))[0];
}
const paired=[], histogram={ABC:0,ADC:0,ABD:0};
let alternateDifferences=0;
for(const b of [false,true])for(const c of [false,true])
for(const protectB of [false,true])for(const mode of ["ready","missing","alias"]){
  const xs=readyBatch();
  xs[1].protected=protectB;
  if(b)xs[1].evidence.push(proof(xs[1],"issuer"));
  if(c)xs[2].evidence.push(proof(xs[2],"venue"));
  if(mode==="missing")xs.pop();
  if(mode==="alias") {
    xs[3].pool=xs[1].pool;
    for (const e of xs[3].evidence) e.key=key(xs[3]); // isolate physical duplication
  }
  const snapshot=JSON.stringify(xs),p=select(xs), expected=oracle(b,c,protectB,mode==="ready");
  check(ids(p.reference)==="ABC" && ids(p.guard)===expected,"factorial mismatch");
  check(JSON.stringify(xs)===snapshot,"roster mutated");
  for(const arm of Object.values(p))for(const [slot,id,rank,gates,budget] of arm){
    check(xs[rank-1].id===id && xs[rank-1].checks===gates &&
          xs[slot-1].budget===budget,"gate, rank or budget changed");
  }
  // Counterfactual with the opposite displacement order and a fallback E
  // behind unusable D. This line calculates sensitivity only.
  const alt=mode==="ready"?"D":mode==="alias"?"E":null;
  const other=!alt?"ABC":b&&!protectB?"A"+alt+"C":c?"AB"+alt:"ABC";
  if(other!==expected) alternateDifferences++;
  histogram[expected]++;
  paired.push({b,c,protectB,mode,expected,charges:p.guard.length});
}
check(alternateDifferences===6,"policy sensitivity");
check(histogram.ABC===19&&histogram.ADC===1&&histogram.ABD===4,"coverage");
const probes=[];
function test(name,mutate,expect){
  const xs=readyBatch(),[,b,c,d]=xs, block=proof(c);
  c.evidence.push(block);
  mutate(xs,b,c,d,block);
  const out=select(xs),got=out===null?"invalid":ids(out.guard);
  check(got===expect,name+" gave "+got);
  probes.push({name,expect});
}
test("sparse reference",x=>delete x[1],"invalid");
test("same direction mirror",(_x,b,c,d,e)=>c.evidence.push({...e}),"ABD");
test("issuer only",(_x,b,c)=>c.evidence=[proof(c,"issuer")],"ABD");
test("revoked at cutoff",(_x,b,c)=>c.evidence.push(proof(c,"venue",false,
  {revision:"2"})),"ABC");
test("earlier dispute",(_x,b,c)=>c.evidence.push(proof(c,"venue",false),
  proof(c,"venue",true,{revision:"2"})),"ABC");
test("same issuer different address",(_x,b,c,d)=>{
  d.mint=b.mint; for(const e of d.evidence)e.key=key(d);
},"ABC");
test("duplicate decision identity",(x,b,c)=>c.id=b.id,"invalid");
test("missing reference rank",(x,b)=>delete b.rank,"invalid");
test("missing standby",x=>x.pop(),"ABC");
test("post-cutoff adverse",(_x,b,c,d,e)=>e.seen=String(cutoff+1n),"ABC");
test("premature finality",(_x,b,c,d,e)=>e.finalized=String(cutoff+1n),"ABC");
test("at exclusive expiry",(_x,b,c,d,e)=>e.until=String(cutoff),"ABC");
test("prior lifecycle",(_x,b,c)=>c.epoch="2","ABC");
test("wrong policy",(_x,b,c,d,e)=>e.policy="p0","ABC");
test("boolean alias",(_x,b,c,d,e)=>e.verdict=1,"ABC");
test("newer malformed",(_x,b,c)=>c.evidence.push(proof(c,"venue",true,
  {revision:"2",event:"?"})),"ABC");
test("contradiction",(_x,b,c)=>c.evidence.push(proof(c,"venue",false)),"ABC");
test("independent issuer finding",(_x,b,c)=>c.evidence.push(
  proof(c,"venue",false),proof(c,"issuer",true)),"ABD");
test("late correction",(_x,b,c)=>c.evidence.push(proof(c,"venue",false,
  {revision:"2",seen:String(cutoff+1n)})),"ABD");
test("reserve unknown",(_x,b,c,d)=>d.evidence=[],"ABC");
test("provider mismatch",(_x,b,c,d)=>d.budget="provider-2","ABC");
test("no second reserve",(x,b,c,d)=>{d.ready=false;x.push(row("E",5));},"ABC");
test("protected remains",(_x,b,c)=>c.protected=true,"ABC");
test("stale proof alone",(_x,b,c)=>c.evidence=[proof(c,"issuer",true,
  {until:String(cutoff-1n)})],"ABC");
// Exact, immutable synthetic batch tokens. A conflicting later delivery
// disputes an already charged batch without changing its selections.
const closed=new Map();
function close(batchId,startId,xs){
  const prior=closed.get(batchId),payload=JSON.stringify([startId,xs]);
  if(prior){
    if(prior.payload!==payload)prior.disputed=true;
    return 0;
  }
  const plan=select(xs);
  closed.set(batchId,{payload,plan,disputed:false});
  return plan?plan.guard.length:0;
}
const x=readyBatch();
x[2].evidence.push(proof(x[2]));
const charges=[close("1","a",x),close("1","a",x)];
// A refusal after selection is an outcome only. A changed start or new
// payload cannot create a fourth nomination or alter the original prefix.
const original=JSON.stringify(closed.get("1").plan);
const refusal={batch:"1",slot:3,id:"D",outcome:"refused"};
check(closed.get(refusal.batch).plan.guard[refusal.slot-1][1]===refusal.id,"wrong link");
charges.push(close("1","b",x),close("1","a",x),close("2","a",x));
check(charges.join(",")==="3,0,0,0,3" && closed.get("1").disputed &&
  JSON.stringify(closed.get("1").plan)===original,"retry or rewrite");
const summary={synthetic:true,cases:paired.length,nominalSlotsPerArm:paired.length*3,
  histogram,alternateDifferences,probes:probes.length,replayedGuardDebits:charges,admissionDecisions:0};
console.log(JSON.stringify(summary));
