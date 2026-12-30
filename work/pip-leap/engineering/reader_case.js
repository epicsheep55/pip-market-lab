"use strict";
/*
Synthetic no-dispatch demonstration. These constructed labels reproduce
aggregate margins only. There are no quotes, prices, provider calls or orders.
*/
function readerCase() {
  const need=(cond,msg)=>{if(!cond)throw Error(msg);};
  const pairs=[[1,3],[2,3],[2,3],[2,3],[3,2],[3,2]];
  const common=2874*3;
  const base=common+pairs.reduce((s,[a])=>s+a,0);
  const preview=common+pairs.reduce((s,[a,b])=>s+b,0);
  const kept=common+pairs.reduce((s,[a,b])=>s+Math.min(a,b),0);
  need(base===8635&&preview===8638&&kept===8633,"margins");
  const cuts=[];
  for(let b=0;b<=base-kept;b++)for(let p=0;p<=preview-kept;p++){
    for(let i=0;i<=b;i++)for(let j=0;j<=p;j++){
      const count=(1779-j)-(1712-i);
      const lowerRate=(1712-i)*(3395-p)-(1779-j)*(3256-b);
      cuts.push({count,lowerRate});
    }
  }
  need(Math.min(...cuts.map(c=>c.count))===62&&Math.max(...cuts.map(c=>c.count))===69,"cut support");
  need(Math.min(...cuts.map(c=>c.lowerRate))===8034,"conditional gap");

  // Construct count-compatible labels only. No claims about actual cycle
  // identities, chronology of underfilled rows, or realizable ranking policy.
  function build(arm){
    const alt=arm===1, repeat=[], rest=[];
    for(let n=0;n<2880;n++){
      const size=n<2874?3:pairs[n-2874][arm];
      for(let j=0;j<size;j++){
        const w=Math.floor(n/120), isRepeat=n<68&&j===0;
        const k=w+"/"+(isRepeat?4:j);
        const group=isRepeat?repeat:rest;
        group.push({key:k,t:n,strict:false,eligible:false,supported:false,hint:false});
      }
    }
    function mark(f,total){
      const r=alt?68:1;
      for(let i=0;i<r;i++)repeat[i][f]=true;
      for(let i=0;i<total-r;i++)rest[i][f]=true;
    }

    mark("strict",alt?1779:1712);
    mark("supported",alt?2845:2727);
    mark("eligible",alt?3395:3256);
    mark("hint",alt?4201:4049);
    const rows=repeat.concat(rest);
    need(rows.every(s=>(!s.strict||s.supported)&&(!s.supported||s.eligible)&&(!s.eligible||s.hint)),"nested");
    const first=new Set(), last=new Map();
    for(const x of rows)if(x.strict) {
      if(last.get(x.key)!==x.t-1)first.add(x.key+"/"+x.t);
      last.set(x.key,x.t);
    }
    return {n:rows.length,strict:rows.filter(s=>s.strict).length,first};
  }
  const a=build(0), b=build(1);
  need(a.n===base&&b.n===preview&&b.strict-a.strict===67,"strict");
  need(a.first.size===b.first.size&&[...a.first].every(k=>b.first.has(k)),"same episodes");

  // Illustrative fixed-point arithmetic. All inputs synthetic, no live costs.
  const cap=820000, principal=750000, reserve=60000;
  const gate=fee=>!Number.isSafeInteger(fee)||fee<0?"unknown":
    fee<=cap-principal-reserve?"arithmetic pass":"over cap";
  need(gate(10000)==="arithmetic pass"&&gate(10001)==="over cap"&&gate(null)==="unknown","cap");
  return {base,preview,kept,strictDelta:b.strict-a.strict,
    extraEpisodeStarts:[...b.first].filter(k=>!a.first.has(k)).length,
    cutCases:cuts.length,feeCases:[10000,10001,null].map(gate)};
}
if(typeof module!=="undefined")module.exports=readerCase;
