"use strict";
/*
Synthetic structural controls. No real packets, network, files, orders or
price estimates. Each integer represents a supplied source time or test value.
Actual release and appointment evidence must be independently authenticated.
*/
function holdingControls() {
  let checks=0;
  const ok=(v,n)=>{if(!v)throw Error(n);checks++;};
  const eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  const P=723662, calendar=[[2,20],[4,0],[6,20],[8,20],[10,0],[12,20],[14,40],[16,20]];
  const times=calendar.flatMap(([h,m])=>{
    let a=Date.UTC(2026,11,27,h,m)/1000;
    return [a,a+1020];
  });
  const label=j=>String(2+Math.floor(j/2))+(j%2?"b":"a");
  const edges=[];
  function add(a,b,kind){edges.push({a,b,kind,delay:times[b]-times[a],mask:(1<<a)|(1<<b)});}
  for(let j=0;j<16;j+=2){
    add(j,j,"immediate");add(j,j+1,"short");
    if(j<14)add(j,j+2,"next");
    if(j===0)add(j,15,"long");
  }
  ok(edges.length===24&&edges.filter(e=>e.kind==="long")[0].delay===51420,"tail");
  ok(eq(edges.filter(e=>e.kind==="next").map(e=>e.delay),[6000,8400,7200,6000,8400,8400,6000]),"irregular next");
  function assess(source,e,cut=Infinity) {
    const a=source[e.a],b=source[e.b];
    for(const r of [a,b]){
      if(!r)return "PENDING";
      if(cut!==Infinity&&!Number.isSafeInteger(r.published))return "UNKNOWN_PUBLICATION";
      if(r.published>cut)return "PENDING";
      if(!r.supported)return "UNSUPPORTED";
      if(!Number.isSafeInteger(r.clock)||!Number.isSafeInteger(r.bank))return "UNVERIFIED";
      if(Number.isSafeInteger(r.published)&&r.published<r.clock)return "CHRONOLOGY";
    }
    if(a.slot!==label(e.a)||b.slot!==label(e.b))return "WRONG_ROLE";
    if(e.kind==="immediate")return e.a===e.b?"SUPPORTED":"WRONG_ANCHOR";
    if(b.bank<=a.bank)return "BANK";
    return Math.abs(b.clock-a.clock-e.delay)<=120?"SUPPORTED":"LAG";
  }

  const make=()=>times.map((clock,j)=>({slot:label(j),clock,bank:500+j,published:clock+2,supported:true}));
  let source=make();
  const edge=(a,k)=>edges.find(e=>e.a===a&&e.kind===k);
  const supports=()=>edges.filter(e=>assess(source,e)==="SUPPORTED").length;
  ok(supports()===24,"complete");
  for(let j=0;j<16;j++){
    source=make();source[j].supported=false;
    const lost=j===15?2:(j%2?1:j===14?3:4);
    ok(24-supports()===lost,"single source "+label(j));
  }
  const S=edge(0,"short"), N=edge(0,"next"), H=edge(0,"long");
  source=make();source[1].clock+=120;source[1].published+=120;
  source[2].clock+=121;source[2].published+=121;
  source[15].clock-=120;
  ok(assess(source,S)==="SUPPORTED"&&assess(source,N)==="LAG"&&assess(source,H)==="SUPPORTED","mixed modes");
  source=make();
  const cutoff=source[1].clock+1;
  ok(assess(source,S,cutoff)==="PENDING"&&assess(source,S,cutoff+1)==="SUPPORTED","knowledge cut");
  source[1].bank=source[0].bank;
  ok(assess(source,S)==="BANK","stale despite publication");
  source=make();source[1].clock=null;
  ok(assess(source,S)==="UNVERIFIED","null source");
  source=make();source[1].published=null;
  ok(assess(source,S,cutoff)==="UNKNOWN_PUBLICATION"&&assess(source,S)==="SUPPORTED","unsupported as of");
  source=make();source[1].published=source[1].clock-1;
  ok(assess(source,S)==="CHRONOLOGY","inverted witness");
  source=make();source[1].slot="1b";
  ok(assess(source,S)==="WRONG_ROLE","no retroactive replacement");
  for(const e of edges.filter(e=>e.kind!=="immediate")){
    for(const delta of [-121,-120,120,121]){
      source=make();source[e.b].clock+=delta;source[e.b].published+=delta;
      ok((assess(source,e)==="SUPPORTED")===(Math.abs(delta)<=120),"exact lag");
    }
  }
  source=make();
  for(const r of source){r.clock+=300;r.published+=300;}
  ok(supports()===24,"lag alone cannot establish appointment identity");

  // For one asset compare edge-based dependencies with an independent fold
  // over every availability mask. This layer fixes all other predicates true.
  const total=[0,0,0,0,0,0];
  for(let m=0;m<65536;m++){
    const yes=j=>(m>>>j)&1;
    let opened=0,short=0,next=0,matched=0;
    for(let j=0;j<=14;j+=2){
      opened+=yes(j);
      short+=yes(j)*yes(j+1);
      if(j<14){
        next+=yes(j)*yes(j+2);
        matched+=yes(j)*yes(j+1)*yes(j+2);
      }
    }
    const long=yes(0)*yes(15);
    let sum=0;
    for(const e of edges)if((e.mask&m)===e.mask)sum++;
    ok(sum===opened+short+next+long,"support dependency");
    const counts=[opened,short,next,long,matched,Number(long&&short===8)];
    for(let k=0;k<counts.length;k++)total[k]+=counts[k];
  }
  ok(eq(total,[8*32768,8*16384,7*16384,16384,7*8192,1]),"mask counts");
  function contrast(h,shorts){
    if(!Number.isSafeInteger(h)||h<=0||shorts.length!==8)return null;
    let answer=BigInt(h)-BigInt(P);
    for(const z of shorts){
      if(!Number.isSafeInteger(z)||z<=0)return null;
      answer-=BigInt(z)-BigInt(P);
    }
    return answer;
  }
  ok(contrast(P,Array(8).fill(P))===0n,"eight principal resets");
  ok(contrast(P-1,Array(8).fill(P-1))===7n,"not gross proceeds");
  ok(contrast(P,[P,P,P,P,null,P,P,P])===null,"no imputation");
  ok(contrast(P,Array(7).fill(P))===null,"missing tail");
  return {mode:"synthetic",checks,assets:4,plannedEntries:32,plannedReversals:96,
    masksPerAsset:65536,maskTotals:{immediate:total[0],short:total[1],next:total[2],
    long:total[3],matchedShortNext:total[4],longVersusEightShort:total[5]}};
}
if(typeof module!=="undefined")module.exports=holdingControls;
