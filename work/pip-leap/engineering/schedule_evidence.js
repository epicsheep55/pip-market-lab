"use strict";
/* Pure replay of a PRE-AUTHENTICATED normalized schedule, not a raw market
   parser. The caller supplies an immutable plan committed before exposure.
   authorize(planBytes, eventBytes) must independently bind authority, role,
   release order, first-receipt proof and source content for the complete row.
   Canonical ASCII arrays avoid object-key aliases. See Schedule-evidence.md. */
function scheduleEvidence(planBytes, events, authorize, frontier) {
  const check=(ok,why)=>{ if (!ok) throw Error(why); };
  const exact=(a,n)=>Array.isArray(a)&&a.length===n;
  const id=s=>typeof s==="string"&&/^[A-Za-z0-9_-]{1,128}$/.test(s);
  const seq=n=>Number.isSafeInteger(n)&&n>0;
  const unique=a=>new Set(a).size===a.length;
  function parse(raw) {
    check(typeof raw==="string"&&raw.length<=65536&&/^[ -~]+$/.test(raw),"framing");
    const a=JSON.parse(raw);
    check(Array.isArray(a)&&raw===JSON.stringify(a),"noncanonical");
    return a;
  }
  const plan=parse(planBytes);
  check(exact(plan,5),"plan");
  const [run,markets,slots,roles,partitioned]=plan;
  check(id(run)&&typeof partitioned==="boolean"&&Array.isArray(markets)&&
        markets.length&&unique(markets)&&markets.every(k=>id(k)&&k!=="ALL"),"markets");
  check(Array.isArray(slots)&&slots.length&&slots.every(v=>exact(v,2)&&v.every(id))&&
        unique(slots.map(v=>v[0]))&&unique(slots.map(v=>v[1])),"appointments");
  const permits=new Map(slots), cases=new Map();
  for(const [slot] of slots)
    cases.set(slot,{announced:null,seal:null,issues:new Set(),late:[]});
  check(Array.isArray(roles)&&roles.every(r=>exact(r,2)&&id(r[0])&&
        Array.isArray(r[1])&&r[1].length&&unique(r[1].map(x=>JSON.stringify(x)))&&
        r[1].every(x=>exact(x,2)&&cases.has(x[0])&&markets.includes(x[1])))&&
        unique(roles.map(r=>r[0])),"use edges");

  function outcome(x,cut) {
    check(Array.isArray(x)&&seq(cut),"outcome");
    const kind=x[0];
    if(kind==="ABSENT"||kind==="UNKNOWN") {
      check(exact(x,1),"absence branch");
      return markets.map(()=>kind);
    }
    check(seq(x[1])&&x[1]<=cut&&id(x[2]),"receipt order");
    if(kind==="NO_BANK"||kind==="FAILED"||kind==="DISPUTED") {
      check(exact(x,3),"terminal branch");
      return markets.map(()=>kind);
    }
    check(kind==="FRAME"&&exact(x,6)&&typeof x[3]==="string"&&
        /^[1-9][0-9]{0,19}$/.test(x[3])&&BigInt(x[3])<2n**64n&&seq(x[4]),"bank");
    const grid=x[5];
    const states=["OBSERVED","INVALID","UNAVAILABLE","UNSUPPORTED"];
    check(exact(grid,markets.length)&&grid.every((p,i)=>
      exact(p,2)&&p[0]===markets[i]&&states.includes(p[1])),"market roster");
    return grid.map(p=>p[1]);
  }
  const accepted=new Map(), ordinals=new Set(),receipts=new Set();
  check(Array.isArray(events)&&typeof authorize==="function","input");
  for(const raw of events) {
    const e=parse(raw);
    check(exact(e,6)&&authorize(planBytes,raw)===true,"authority");
    const [namespace,n,event,slot,permit,op]=e;
    check(namespace===run&&seq(n)&&id(event)&&permits.has(slot)&&
          permits.get(slot)===permit&&Array.isArray(op),"identity");
    if(accepted.has(event)) {
      check(accepted.get(event)===raw,"conflicting event ID");
      continue;
    }
    check(n===accepted.size+1,"publication gap or reorder");
    const c=cases.get(slot);
    if(op[0]==="ANNOUNCE") {
      check(exact(op,2)&&id(op[1])&&!c.announced&&!c.seal,"announcement");
      c.announced=op[1];
    } else if(op[0]==="SEAL") {
      check(exact(op,4)&&op[3]===c.announced,"announcement binding");
      const values=outcome(op[2],op[1]);
      if(c.seal) {
        // Two distinct authoritative seals for one attempt are equivocation.
        c.issues.add("ALL");
      } else {
        if(op[2].length>1) {
          const [,ordinal,receipt]=op[2];
          check(!ordinals.has(ordinal)&&!receipts.has(receipt),"receipt reused");
          ordinals.add(ordinal);receipts.add(receipt);
        }
        c.seal={id:event,cut:op[1],values,isFrame:op[2][0]==="FRAME"};
      }
    } else {
      check(c.seal&&op[1]===c.seal.id,"unbound incident");
      if(op[0]==="LATE") {
        check(exact(op,4)&&seq(op[2])&&op[2]>c.seal.cut&&id(op[3]),"late receipt");
        check(!ordinals.has(op[2])&&!receipts.has(op[3]),"late receipt reused");
        ordinals.add(op[2]);receipts.add(op[3]);
        c.late.push(event);
      } else {
        check(op[0]==="ISSUE"&&exact(op,4)&&id(op[3])&&
              (op[2]==="ALL"||markets.includes(op[2])),"incident scope");
        c.issues.add(partitioned&&c.seal.isFrame?op[2]:"ALL");
      }
    }
    accepted.set(event,raw);
  }
  check(accepted.size===frontier&&Number.isSafeInteger(frontier),"incomplete frontier");
  function value(slot,k,now) {
    const c=cases.get(slot);
    if(!c.seal)return c.announced?"ANNOUNCED":"UNRELEASED";
    if(now&&(c.issues.has("ALL")||c.issues.has(k)))return "DISPUTED";
    return c.seal.values[markets.indexOf(k)];
  }
  const ledger=slots.map(([slot])=>{
    const c=cases.get(slot);
    return {slot,seal:c.seal?.id??null,late:c.late,
      markets:markets.map(k=>[k,value(slot,k,false),value(slot,k,true)])};
  });
  const uses=roles.map(([role,refs])=>{
    const asIssued=refs.map(([s,k])=>value(s,k,false));
    const verified=refs.map(([s,k])=>value(s,k,true));
    const eligible=a=>a.every(v=>v==="OBSERVED");
    return {role,asIssued,verified,original:eligible(asIssued),current:eligible(verified)};
  });
  const freeze=v=>{
    if(v&&typeof v==="object"){Object.values(v).forEach(freeze);Object.freeze(v);}
    return v;
  };
  return freeze({run,ledger,uses,accepted:[...accepted.values()]});
}
if(typeof module!=="undefined")module.exports=scheduleEvidence;
