"use strict";
/* Isolated proof over trusted normalized snapshots supplied by the caller.
   No IO, no source authentication. Atom and Q values use decimal strings.
   The factory returns traces of the planned legs, never a trade instruction. */
function routeProof(run,index,a,b){
  const Q=1n<<64n,D=1000000n,M=100000000n;
  const t=["JUP","RAY","PYTH"],U="USDC",W="WSOL",scale=x=>x===W?9:6;
  const tokens=[...t,W];
  const keys=[W+"-"+U,...t.flatMap(x=>[x+"-"+U,x+"-"+W])];
  const safe=x=>Number.isSafeInteger(x)&&x>0;
  const label=x=>typeof x==="string"&&/^[A-Za-z0-9_-]{1,128}$/.test(x);
  const demand=(v,s)=>{if(!v)throw Error(s)};
  const uint=(s,width=64,zero=false)=>{
    demand(typeof s==="string"&&s.length>0&&s.length<=(width===64?20:39)&&
      !/[^0-9]/.test(s)&&(s==="0"||s[0]!=="0"),"decimal");
    const x=BigInt(s);
    demand((zero||x>0n)&&x<(1n<<BigInt(width)),"range");
    return x;
  };
  demand(label(run)&&safe(index)&&index>=2&&index<=9,"scheduled start");
  const minutes=[140,240,380,500,600,740,880,980][index-2];
  const start=Date.UTC(2026,11,27)/1000+minutes*60;
  const frameGate=(f,phase)=>{
    if(f===null)return "PENDING";
    demand(f.slot===index+phase&&label(f.receipt),"role");
    if(f.status==="NO_BANK"){
      demand(f.clock===null&&f.bank===null&&f.pools===null,"no-bank branch");
      return "NO_BANK";
    }
    if(f.status==="DISPUTED")return "DISPUTED";
    demand(f.status==="FRAME"&&safe(f.clock)&&uint(f.bank)&&f.pools&&
      Object.keys(f.pools).length===7&&keys.every(k=>Object.hasOwn(f.pools,k)),"frame");
    const ids=keys.map(k=>f.pools[k]?.id);
    demand(ids.every(label)&&new Set(ids).size===7,"pool identity");
    return null;
  };
  const gateA=frameGate(a,"a"),gateB=frameGate(b,"b");
  if(a&&b)demand(a.receipt!==b.receipt,"receipt alias");
  const gate=(timed,holding)=>{
    if(gateA)return gateA;
    if(holding&&(a.clock<start-60||a.clock>=start+92))return "A_CALENDAR";
    if(!timed)return null;
    if(gateB)return gateB;
    if(holding&&(b.clock<start+960||b.clock>=start+1112))return "B_CALENDAR";
    if(uint(b.bank)<=uint(a.bank))return "BANK_ORDER";
    const dt=b.clock-a.clock;
    return dt<900||dt>1140?"DURATION":null;
  };
  const ceil=(n,d)=>(n+d-1n)/d;
  function swap(p,f,src,dst,g){
    demand(p&&label(p.id)&&typeof p.ok==="boolean","pool evidence");
    if(!p.ok)return ["UNAVAILABLE"];
    if(uint(p.bank)!==uint(f.bank)||f.receipt!==p.receipt)return ["POOL_BINDING"];
    const down=p.t0===src&&p.t1===dst;
    demand((down||p.t0===dst&&p.t1===src)&&p.d0===scale(p.t0)&&
      p.d1===scale(p.t1),"mint or unit");
    const s=uint(p.sqrt,128),L=uint(p.L,128,true),lo=uint(p.lower,128),hi=uint(p.upper,128);
    const fee=uint(p.ppm,64,true),cap=[uint(p.cap0,64,true),uint(p.cap1,64,true)];
    demand(fee<D&&lo<hi,"fee or bounds");
    const valid=q=>q>lo+ceil(lo,M)&&q<hi-ceil(hi,M);
    if(!valid(s)||!L)return ["INTERIOR"];
    const n=g*(D-fee)/D;
    if(!n)return ["ZERO_NET"];
    const e=down?s-n*s*s/(L*Q+n*s):s+n*Q/L;
    if(!valid(e))return ["END_GUARD"];
    const y=down?L*(s-e)/Q:L*Q*(e-s)/(s*e);
    if(!y)return ["DUST"];
    if(y>cap[down?1:0])return ["CAP"];
    return ["OK",String(n),String(y)];
  }
  const traces=[],counts={Depth:[0,0,0],Holding:[0,0,0]};
  function path(x,via,holding){
    const name=holding?"Holding":"Depth",r=via?"via":"direct";
    const root=[run,index,name,x,r].join("/");
    const nodes=via?[U,W,x]:[U,x],reverse=nodes.slice().reverse();
    let entry;
    for(const [i,branch] of ["buy","immediate","short"].entries()){
      const timed=i===2,f=timed?b:a,mints=i?reverse:nodes;
      let lot=i?entry:{id:root+"/principal",q:723662n};
      const legs=[];
      for(let j=0;j<mints.length-1;j++){
        const src=mints[j],dst=mints[j+1],key=nodes.includes(W)&&
          (src===U||dst===U)?W+"-"+U:x+"-"+(via?W:U);
        const id=root+"/"+branch+"/"+j;
        const reason=lot.q===null?"BLOCKED":gate(timed,holding);
        const pool=reason?null:f.pools[key];
        const result=reason?[reason]:swap(pool,f,src,dst,lot.q);
        legs.push([id,lot.id,key,src,scale(src),dst,scale(dst),
          lot.q===null?null:String(lot.q),index+(timed?"b":"a"),f?.receipt??null,
          f?.bank??null,f?.clock??null,pool?[pool.id,pool.receipt??null,pool.bank??null]:null,pool?.ppm??null,result]);
        lot={id,q:result[0]==="OK"?uint(result[2]):null};
      }
      if(!i)entry=lot;
      if(lot.q!==null)counts[name][i]++;
      traces.push([root,branch,legs,lot.q===null?null:String(lot.q)]);
    }
  }
  for(const x of t){path(x,false,false);path(x,true,false);}
  for(const x of tokens)path(x,false,true);
  // Recompute all registered legs. Compare canonical transcripts exactly.
  const transcript=JSON.stringify(traces);
  return {transcript,counts,matches:raw=>typeof raw==="string"&&raw===transcript};
}
if(typeof module!=="undefined")module.exports=routeProof;
