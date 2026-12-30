'use strict';
const Room=(()=>{
 const U=10000000n,maximum=(a,b)=>a>b?a:b,minimum=(a,b)=>a<b?a:b,ceil=(a,b)=>(a+b-1n)/b;
 const safe=(a,lo,hi)=>Number.isSafeInteger(a)&&a>=lo&&a<=hi;
 const asUnits=(micro)=>BigInt(micro)*U;
 const moneyK=new Set(['initial','lock','entry','exit','principal','cost','ceiling','best','trigger','margin','mark_min','after_70bp']);
 function gross(q,riseBp,rate){
   if(!safe(riseBp,-1500,3000)||!safe(rate,9950,10050))throw Error('control');
   return q.raw*BigInt(10000+riseBp)/10000n * minimum(U,BigInt(rate)*1000n)-q.exit-q.cost
 }
 function calculate(k){
  if(!k||!safe(k.plan,420000,820000)||!safe(k.sol,100,15000)||!safe(k.equity,420,828)||
   !safe(k.rate,9950,10050)||!safe(k.fee,5000,50000)||!['standard','extended'].includes(k.program)||
   !['both','token','bridge','reuse'].includes(k.opening))throw Error('invalid case');
  const plan=BigInt(k.plan),unit=BigInt(k.sol)*100n,rate=BigInt(k.rate)*1000n;
  const valuation=minimum(U,rate),charge=maximum(U,rate);
  const cap=minimum(820000n,BigInt(k.equity)*1000n),floor=ceil(asUnits(420000n),valuation);
  const ata=k.program==='extended'?767350n:754475n,bridge=754475n,fee=BigInt(k.fee);
  const lamports=({both:ata+bridge,token:ata,bridge:bridge,reuse:0n})[k.opening];
  const initial=floor*charge+5050000n*unit;
  const lock=lamports*unit,entry=fee*unit,exit=50000n*unit;
  const q={cap,minimum:floor,initial,lock,entry,exit,lamports};
  const room=cap*U-floor*charge,perCent=5050000n*100n;
  q.limitCents=room<0n?-ceil(-room,perCent):room/perCent;
  q.opening_min=(85n*(lock+entry)+100n*exit)/(97n*valuation-85n*charge)+1n;
  if(initial>cap*U){q.state='reserve';return q}
  const target=plan*U/rate;
  const size=r=>minimum((cap*U-(50000n+r)*unit)/charge,maximum(floor,target));
  const pre=size(5000000n);
  const reserve=target>pre?ata+bridge:5000000n;
  const raw=size(reserve),principal=raw*charge,cost=principal+entry+lock;
  const ceiling=raw*valuation*97n/100n,best=ceiling-exit,trigger=cost*85n/100n,margin=best-trigger;
  const mark_min=trigger+exit,q95=ceil(principal*95n/100n+entry+exit,valuation),qstop=mark_min/valuation+1n;
  const qnow=maximum(q95,qstop),recover=ceil(cost+exit,valuation),positive=(cost+exit)/valuation+1n;
  const no_lock=ceil(principal+entry+exit,valuation),gas_room=10000000n-fee-lamports-1000000n-150000n;
  if(raw<floor||cost>cap*U||gas_room<0n||(raw>=q.opening_min)!==(margin>0n))throw Error('bounds');
  Object.assign(q,{state:margin>0n?'unknown':'stop',raw,pre,reserve,principal,cost,ceiling,best,trigger,margin,mark_min,q95,qstop,qnow,recover,positive,no_lock,gas_room});
  q.after_70bp=gross(q,70,k.rate);
  return q
 }
 function priceCeiling(k){
   // At a fixed equity and rate the amount never rises with network cost.
   // A smaller reserve can only preserve the original target or reduce it.
   let lo=99,hi=15001;
   while(hi-lo>1){
     const sol=Math.floor((lo+hi)/2);
     if(calculate({...k,sol}).state==='unknown')lo=sol;else hi=sol
   }
   return lo
 }
 return {U,calculate,moneyK,gross,asUnits,priceCeiling}
})();
if(typeof module!=='undefined'&&module.exports)module.exports=Room;
