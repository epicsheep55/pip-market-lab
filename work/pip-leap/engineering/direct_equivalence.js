"use strict";
/* Independent exact normalization controls for common direct marks.
   Synthetic inputs only. No file or network calls. Q64.64 and atom-valued
   integers are bigint throughout. Clock values are safe whole UTC seconds.
   Frame witnesses here are synthetic opaque IDs, never proof of capture. */
function directControls(){
  const Q=1n<<64n,D=1000000n,M=100000000n,P=723662n,U="USDC";
  const tokens=["JUP","RAY","PYTH"];
  const times=[[2,20],[4,0],[6,20],[8,20],[10,0],[12,20],[14,40],[16,20]]
    .flatMap(([h,m])=>{const a=Date.UTC(2026,11,27,h,m)/1000;return [a,a+1020]});
  const label=i=>(2+Math.floor(i/2))+(i%2?"b":"a");
  const ceil=(a,b)=>(a+b-1n)/b;
  const isint=x=>Number.isSafeInteger(x)&&x>0;
  const uint=(n,h)=>typeof n==="bigint"&&n>=0n&&n<h;
  const pair=(p,t)=>p.t0===U&&p.t1===t||p.t0===t&&p.t1===U;
  const valid=(p,t)=>p&&p.ok===true&&pair(p,t)&&p.d0===6&&p.d1===6&&
    uint(p.fee,D)&&Number.isSafeInteger(p.tick)&&p.tick>=-(2**31)&&p.tick<2**31&&
    isint(p.spacing)&&p.spacing<=65535&&
    [p.sqrt,p.lower,p.upper,p.liquidity].every(v=>uint(v,Q*Q)&&v>0n)&&
    p.lower<p.upper&&uint(p.usable0,Q)&&uint(p.usable1,Q);

  // Exact direction-specific single-leg formula using ceil and subtraction.
  // Rounds end sqrt before computing output. Returns null on insufficient size.
  function byCeil(p,src,g){
    const s=p.sqrt,L=p.liquidity;
    const left=p.lower+ceil(p.lower,M),right=p.upper-ceil(p.upper,M);
    const n=g*(D-p.fee)/D;
    if(s<=left||s>=right||n===0n)return null;
    let e,amount,limit;
    if(src===p.t0){
      e=ceil(L*Q*s,L*Q+n*s);
      amount=L*(s-e)/Q; limit=p.usable1;
    }else{
      e=s+n*Q/L;
      amount=L*Q*(e-s)/(s*e);limit=p.usable0;
    }
    return e>left&&e<right&&amount>0n&&amount<=limit?amount:null;
  }
  // Independent difference form. Guard uses integer cross products:
  // x > B+ceil(B/M) iff x-1-B >= B/M, and likewise for upper.
  function byDelta(p,src,g){
    const s=p.sqrt,L=p.liquidity;
    const interior=x=>(x-p.lower-1n)*M>=p.lower&&(p.upper-x-1n)*M>=p.upper;
    const net=g-ceil(g*p.fee,D);
    if(net<=0n||!interior(s))return null;
    const down=src===p.t0;
    const delta=down?net*s*s/(L*Q+net*s):Q*net/L;
    const e=down?s-delta:s+delta;
    if(!interior(e))return null;
    const out=down?L*delta/Q:L*Q*delta/(s*e);
    const cap=down?p.usable1:p.usable0;
    return out>0n&&out<=cap?out:null;
  }
  function read(f,t,j,holding){
    return f&&f.slot===label(j)&&f.key===t+"-"+U&&isint(f.clock)&&isint(f.bank)&&
      f.receipt&&valid(f.p,t)&&(!holding||(times[j]-60<=f.clock&&f.clock<times[j]+92));
  }
  function marks(a,b,t,j,holding){
    if(!read(a,t,j,holding))return [null,null,null];
    const fn=holding?byDelta:byCeil;
    const bought=fn(a.p,U,P);
    if(bought===null)return [null,null,null];
    const immediate=fn(a.p,t,bought);
    const ok=read(b,t,j+1,holding)&&b.bank>a.bank&&
      (holding?Math.abs((b.clock-a.clock)-1020)<=120:
          b.clock-a.clock>=900&&b.clock-a.clock<=1140);
    return [bought,immediate,ok?fn(b.p,t,bought):null];
  }
  const idFields=["slot","clock","bank","receipt","key"];
  const poolFields=["ok","t0","t1","d0","d1","fee","tick","spacing",
    "sqrt","liquidity","lower","upper","usable0","usable1"];
  const same=(a,b)=>idFields.every(k=>a[k]===b[k])&&poolFields.every(k=>a.p[k]===b.p[k]);
  const agree=(a,b)=>a.length===b.length&&a.every((x,j)=>x===b[j]);
  const frame=(j,t,flip=false,s=Q,L=Q,fee=0n)=>({
    slot:label(j),key:t+"-"+U,clock:times[j],bank:3000+j,receipt:"fixture-"+j,
    p:{ok:true,t0:flip?U:t,t1:flip?t:U,d0:6,d1:6,fee,tick:0,spacing:64,
      sqrt:s,liquidity:L,lower:s-s/100n,upper:s+s/100n,usable0:Q-1n,usable1:Q-1n}
  });
  let checks=0;
  const assert=(v,why)=>{if(!v)throw Error(why);checks++};
  let vectors=0,priced=0,unsupported=0,timeVectors=0;
  for(const t of tokens)for(let j=0;j<16;j+=2)for(const flip of [false,true])
    for(const s of [Q/4n,3n*Q/4n,Q,5n*Q/4n,7n*Q/2n])
    for(const L of [Q/3n,Q,3n*Q,101n*Q])
    for(const fee of [0n,1n,2499n,2500n,999999n]){
      const a=frame(j,t,flip,s,L,fee),b=frame(j+1,t,flip,s+s/1000n,L+3n,fee);
      const x=marks(a,b,t,j,false),y=marks(a,b,t,j,true);
      assert(agree(x,y),"directional quotient equivalence");
      assert(x[1]===null||x[1]<P,"static zero-fee bound");
      const source=frame(j,t,flip,s,L,fee);
      assert(same(a,source),"state remained unchanged");
      vectors++;
      for(const value of x)if(value===null)unsupported++;else priced++;
    }
  const t="JUP",a=frame(0,t),b=frame(1,t);
  const good=marks(a,b,t,0,true);
  assert(agree(good,[723661n,723660n,723660n]),"equal-state anchor");
  // The same evidence supports differing times only on the common gate.
  for(let x=-61;x<=92;x++)for(let y=-61;y<=92;y++){
    const A={...a,clock:a.clock+x},B={...b,clock:b.clock+y};
    const d=marks(A,B,t,0,false),h=marks(A,B,t,0,true);
    const validA=x>=-60&&x<92,validB=y>=-60&&y<92,validLag=Math.abs(y-x)<=120;
    assert(d[2]!==null===validLag,"depth relative timing");
    assert(h[2]!==null===(validA&&validB&&validLag),"holding relative and absolute timing");
    assert(h[2]===null||h[2]===d[2],"common output");
    assert((h[0]===null)===!validA&&(h[1]===null)===!validA,"entry independent");
    timeVectors++;
  }
  const duplicate={...a,receipt:"unlinked-source"};
  assert(agree(marks(duplicate,b,t,0,true),good)&&!same(a,duplicate),"equal numbers, wrong ancestry");
  const misleading={...a,p:{...a.p,tick:1}};
  assert(agree(marks(misleading,b,t,0,true),good)&&!same(a,misleading),"unbound metadata");
  assert(marks(a,{...b,bank:a.bank},t,0,true)[2]===null,"no bank progression");
  assert(marks(a,{...b,slot:"3b"},t,0,true)[2]===null,"later role drift");
  assert(agree(marks(a,null,t,0,true),[good[0],good[1],null]),"no substitute for b");
  assert(agree(marks({...a,key:"RAY-USDC"},b,t,0,true),[null,null,null]),"pool swap");
  assert(agree(marks({...a,p:{...a.p,usable1:good[1]-1n}},b,t,0,true),
                  [good[0],null,good[2]]),"unsupported immediate only");
  assert(agree(marks(a,{...b,p:{...b.p,usable1:good[2]-1n}},t,0,true),
                  [good[0],good[1],null]),"unsupported later only");
  assert(agree(marks(a,{...b,p:{...b.p,usable1:good[2]}},t,0,true),good),"vault equality");
  assert(agree(marks({...a,p:{...a.p,usable0:good[0]-1n}},b,t,0,true),
               [null,null,null]),"entry suppression");
  assert(agree(marks({...a,p:{...a.p,fee:1}},b,t,0,true),[null,null,null]),"typed fee");
  const cliff={...a.p,sqrt:Q+184467440739n,lower:Q,upper:2n*Q};
  for(const fn of [byCeil,byDelta]){
    assert(fn(cliff,t,1n)===null,"clearance equality");
    assert(fn({...cliff,sqrt:cliff.sqrt+1n},t,1n)===1n,"single atom inside");
    assert(fn({...cliff,sqrt:cliff.sqrt+1n,liquidity:3n*Q/4n},t,1n)===null,"zero out despite clearance");
    assert(fn({...a.p,liquidity:3n*Q},U,P)===723659n,"round endpoint first");
  }
  const ideal=3n*Q*P/(3n*Q+P);
  assert(ideal===723661n,"unrounded rational control");
  return {mode:"synthetic",checks,vectors,priced,unsupported,timeVectors,coveredTokens:tokens};
}
if(typeof module!=="undefined")module.exports=directControls;
