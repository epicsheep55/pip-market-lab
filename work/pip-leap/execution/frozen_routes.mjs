// Deterministic synthetic arithmetic only. No external state, imports or account calls.
const simulate=()=>{
  const Q=1n<<64n,P=723662n;
  const ceil=(x,y)=>(x+y-1n)/y;
  let checks=0;
  const check=(b,n)=>{ if(!b)throw Error(n); ++checks; };
  function isqrt(x){
    let lo=0n,hi=1n;
    while(hi*hi<=x)hi*=2n;
    while(hi-lo>1n){const m=(lo+hi)/2n;if(m*m<=x)lo=m;else hi=m;}
    return lo;
  }
  const sw=isqrt(100000n*Q*Q/6129n);
  const pool=(id,s=Q,L=100000000n)=>({id,s,L,lo:s*9n/10n,hi:s*11n/10n});
  function swap(p,zeroIn,g,ppm=2000n) {
    // Token 0 in reduces the encoded square root of the token 1 / token 0 price.
    const {s,L}=p;
    const fee=ceil(g*ppm,1000000n), n=g-fee;
    check(n>0n&&L>0n&&p.lo<s&&s<p.hi,'empty or unsupported input');
    const t=zeroIn?ceil(L*Q*s,L*Q+n*s):s+n*Q/L;
    if(t<=p.lo||t>=p.hi)return {refused:'range boundary'};
    const dx1=L*(t>s?t-s:s-t), dx0=dx1*Q;
    const used=zeroIn?ceil(dx0,s*t):ceil(dx1,Q);
    const out=zeroIn?dx1/Q:dx0/(s*t);
    check(out>0n&&used===n,'unspent or zero output');
    return {pool:p.id,start:s,end:t,charged:g,fee,used,out,zeroIn};
  }
  function cycle(path,stale=false){
    const states=new Map(),legs=[];
    let debit=P;
    const reverse=path.slice().reverse().map(([p,d])=>[p,!d]);
    for(const [initial,direction] of path.concat(reverse)){
      const p=stale?initial:(states.get(initial.id)||initial);
      const event=swap(p,direction,debit);
      check(!event.refused,'out of single range');
      legs.push(event);
      states.set(p.id,{...p,s:event.end});
      debit=event.out;
    }
    return {legs,terminal:debit,afterNetwork:debit-P-6129n};
  }
  const direct=[[pool('U/X'),true]];
  const wrapped=[[pool('U/W',sw),true],[pool('X/W',sw),false]];
  const D=cycle(direct),W=cycle(wrapped),oldD=cycle(direct,true),oldW=cycle(wrapped,true);
  // Fixed example, not real pool parameters. These assertions pin all intermediate floor results.
  const eq=(a,b)=>a.length===b.length&&a.every((v,i)=>v===b[i]);
  check(eq(D.legs.map(x=>x.out),[717035n,720778n]),'direct legs');
  check(eq(W.legs.map(x=>x.out),[11449543n,681072n,11404398n,718048n]),'bridge legs');
  check(D.terminal<=P&&W.terminal<=P,'same path cannot create quote');
  check(oldD.terminal===710515n&&oldW.terminal===643073n,'stale controls');
  check(D.afterNetwork===-9013n&&W.afterNetwork===-11743n,'two network payments');
  for(const data of [D,W]) for(let i=0;i<data.legs.length;i++){
    const k=data.legs[i];
    check(k.used+k.fee===k.charged,'raw input conservation');
    if(i) check(k.charged===data.legs[i-1].out,'wallet debit');
    if(i>=data.legs.length/2) {
      const earlier=data.legs[data.legs.length-1-i];
      check(k.pool===earlier.pool&&k.start===earlier.end&&k.zeroIn!==earlier.zeroIn,'reverse state');
    }
  }
  // Strict range example. Inward encoded boundaries exclude exact touches.
  const p1={...pool('step1',Q,2888860n),lo:ceil(4n*Q,5n)};
  const p2={...pool('step2',Q,2883080n),hi:6n*Q/5n};
  const a=swap(p1,true,P),b=swap(p2,false,a.out);
  check(a.used===722214n&&a.out===577771n,'step one');
  check(b.used===576615n&&b.out===480512n,'step two');
  check(swap(p1,true,P+1n).refused==='range boundary','one more input');
  check(swap({...p2,L:2883075n},false,a.out).refused==='range boundary','next tick');
  const q0={...pool('isolated',Q,2n*P),lo:Q/2n,hi:3n*Q/2n+1n};
  const entry=swap(q0,false,P,0n);
  check(entry.out===482441n&&entry.end===3n*Q/2n,'no fee');
  check(swap({...q0,hi:3n*Q/2n},false,P,0n).refused==='range boundary','one encoded unit');
  const back={...q0,s:entry.end};
  check(swap(back,true,entry.out,0n).out===723661n,'one rounding loss');
  check(swap(back,true,entry.out-1n,0n).out===723660n,'one less token');
  // Determine the first gross amount reaching a target on one specified reverse leg.
  function invert(leg,target){
    const s0=leg.start, snapshot={...pool(leg.pool,leg.pool==='U/X'?Q:sw),s:s0};
    const output=x=>swap(snapshot,leg.zeroIn,x).out;
    check(output(leg.charged)>=target,'target beyond modeled balance');
    let lo=0n,hi=leg.charged;
    while(hi-lo>1n){const mid=(lo+hi)/2n;if(output(mid)>=target)hi=mid;else lo=mid;}
    check(output(hi-1n)<target&&output(hi)>=target,'threshold');
    return hi;
  }
  function ledger(report,d){
    const scale=100000n,fee=50000n*6129n;
    const opening=P*scale+d*6129n+fee;
    const stop=(85n*opening+100n*fee)/(100n*scale)+1n;
    const principalFloor=ceil(95n*P*scale+200n*fee,100n*scale);
    check(opening<=820000n*scale,'entry cap');
    check(97n*P*scale>85n*opening+100n*fee,'recovery ceiling');
    check(principalFloor===693608n,'95 percent floor');
    const threshold=stop>principalFloor?stop:principalFloor;
    const inverse=[];
    let required=threshold;
    for(const leg of report.legs.slice(report.legs.length/2).reverse()){
      required=invert(leg,required);inverse.push({pool:leg.pool,grossNeeded:required});
    }
    return {opening,stop,principalFloor,inverse,requiredNative:d+100000n,
      cashFloor:ceil(opening+fee,scale),unreleasedCashChange:report.afterNetwork*scale-d*6129n};
  }
  const directTest=ledger(D,767350n),wrappedTest=ledger(W,1521825n);
  check(directTest.stop===660759n&&wrappedTest.stop===700064n,'setup cost');
  check(directTest.cashFloor===776822n&&wrappedTest.cashFloor===823064n,'unreleased cash');
  return {checks,direct:D,wrapped:W,staleDirect:oldD.terminal,staleWrapped:oldW.terminal,
    directTest,wrappedTest};
};
const report=simulate();
console.log(JSON.stringify(report,(_,v)=>typeof v==='bigint'?v.toString():v,2));
