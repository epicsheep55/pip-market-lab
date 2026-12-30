// Synthetic only. No measurements are loaded or produced.
"use strict";
const {audit,roles,mandatory,veto} = require("./timing.cjs");
const original = require("./first/timing.cjs");
const {deepStrictEqual:eq,ok} = require("node:assert/strict");
const {createHash} = require("node:crypto");
const path = require("node:path");
const fs = require("node:fs");
const hash = x => createHash("sha256").update(x).digest("hex");
const sample = {cycle:7,run:"test",candidate:"fictional",clock:"collector",policy:"strength-pool-v1"};
const ordering = [...mandatory,...roles.filter(k=>!mandatory.includes(k))];
function fixture(n=10) {
    return {...sample,reference:false,faults:0,cutoff:{tick:60,seq:60},
        ballots:ordering.map((role,i)=>({...sample,role,vote:i<n?"YES":"NO",
            received:{tick:i+1,seq:i+1}}))};
}
const edit = (fn,n) => {const d=fixture(n); fn(d); return d;};
const bad = {
    blank_run:d=>{d.run=" ";for(const v of d.ballots)v.run=d.run;},
    contradictory_reference:d=>d.ballots[0].reference=true,
    mixed_cycle:d=>d.ballots[0].cycle=8, mixed_policy:d=>d.ballots[0].policy="other",
    mixed_run:d=>d.ballots[0].run="other", mixed_candidate:d=>d.ballots[5].candidate="other",
    mixed_clock:d=>d.ballots[5].clock="other", missing_vote:d=>d.ballots.pop(),
    duplicate_role:d=>d.ballots[0].role=d.ballots[1].role,
    extra_vote:d=>d.ballots.push(d.ballots[0]),
    missing_receipt:d=>delete d.ballots[6].received,
    missing_cutoff:d=>delete d.cutoff, bad_vote:d=>d.ballots[3].vote=true,
    unclear_equality:d=>d.ballots[9].received={...d.cutoff}, conflicting_seq:d=>d.ballots[6].received.seq=2,
    late_clock_early_seq:d=>d.ballots[9].received.tick=70,
    reversed_clock:d=>d.ballots[10].received.tick=9, fractional_tick:d=>d.cutoff.tick=60.5,
    no_sequence:d=>delete d.ballots[4].received.seq,
    negative_seq:d=>d.ballots[4].received.seq=-2, unknown_clock:d=>d.clock=null,
    reference_only:d=>d.reference=true, faulty:d=>d.faults=1, unknown_role:d=>d.ballots[11].role="unknown"
};
const rejected={};
for (const [key,fn] of Object.entries(bad)){
    const x=edit(fn);
    eq(audit(x).tenth,"unverifiable");
    eq(audit(x).full,"unverifiable");
    rejected[key]=audit(x).reason;
}
for(const name of ["blank_run","contradictory_reference"])
    eq(original.audit(edit(bad[name])).full,"pattern_only");

// Two different underlying histories project to identical public vote content and tally.
const timely=fixture(), late=edit(d=>d.ballots[9].received={tick:62,seq:62});
function projected(d) {
    return {cycle:d.cycle,at:d.cutoff.tick,yes:d.ballots.filter(x=>x.vote==="YES").length,
        votes:d.ballots.map(x=>({agent:x.role,vote:x.vote,reason:"sample",confidence:50}))};
}
eq(projected(timely),projected(late));
eq(audit(timely).tenth,"on_time");
eq(audit(late).tenth,"late");
eq(audit(late).on_time_yes,9);
const lateNo = edit(d=>d.ballots[11].received={tick:65,seq:65});
eq(audit(lateNo).tenth,"on_time");
eq(audit(lateNo).full,"incomplete_at_cutoff");
eq(audit(edit(d=>d.ballots.reverse())),audit(timely));
eq(audit(edit(d=>d.ballots[9].received={tick:60,seq:59})).tenth,"on_time");
eq(audit(edit(d=>d.ballots[9].received={tick:60,seq:61})).tenth,"late");
eq(audit(fixture(9)).tenth,"not_reached");
eq(audit(fixture(9)).full,"below_ten");
for(const k of mandatory){
    const d=fixture(11);
    d.ballots.find(x=>x.role===k).vote="NO";
    eq(audit(d).count,10);
    eq(audit(d).full,veto.includes(k)?"veto":"mandatory");
}
const tally={};
for(let mask=0;mask<4096;mask++){
    const d=fixture();
    let y=0;
    for (const [i,v] of d.ballots.entries()) {
        v.vote=(mask>>i)&1?"YES":"NO";
        y+=Number(v.vote==="YES");
    }
    const expected=(mask&3)!==3?"veto":(mask&255)!==255?"mandatory":y<10?"below_ten":"pattern_only";
    const x=audit(d);
    eq(x.full,expected);
    eq(x.tenth,y>=10?"on_time":"not_reached");
    tally[expected]=(tally[expected]||0)+1;
}
eq(tally.pattern_only,11);
const proof={type:"synthetic_only",rule_patterns:tally,rejected,regressions_preserved:2,
    common_projection_digest:hash(JSON.stringify(projected(timely))),on_time:audit(timely),
    late:audit(late),late_no:audit(lateNo),
    files:Object.fromEntries(["timing.cjs","first/timing.cjs","test.cjs"].map(k=>[k,hash(fs.readFileSync(path.join(__dirname,k)))]))};
const out=path.join(__dirname,"Synthetic.json");
const bytes=JSON.stringify(proof,null,2)+"\n";
ok(process.argv.length===2 || (process.argv.length===3 && process.argv[2]==="--save"));
if(process.argv[2]==="--save" && !fs.existsSync(out))fs.writeFileSync(out,bytes,{flag:"wx"});
eq(fs.readFileSync(out,"utf8"),bytes);
console.log(hash(bytes),tally,Object.keys(rejected).length,"invalid packets held");
