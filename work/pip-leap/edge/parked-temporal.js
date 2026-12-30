/* Synthetic temporal stress model. Evaluate in V8 or call temporalAudit().
   No live selector import. Three preordered seats and a frozen remaining queue.
   A swap needs a repeated block here unless weakFallback is enabled.
   A hint means a possible PumpSwap lead before deeper proof, never approval.
   Eligibility for a swap uses source-specific inclusive cutoffs. A hint always
   needs independently supported market age at most 90. Strings are synthetic
   identifiers with explicit canonicality flags. Tie order is ASCII for this test.
   Calls do not spill into the next cycle. All service times are illustrative.
   Test order of hints per trace is legacy on legacy state, parked on legacy,
   legacy on parked, parked on parked. All comparisons share the same reserve
   screen, preordered seats and opportunity tape. This isolates which seat is
   displaced, without claiming knowledge of live tie or fallback behavior.
   The warning example requires an observed warning after checking an otherwise
   possible mint and a two-cycle carry. Falsifiers include globally shared
   warnings, a preexisting warning, immediate clearance, or no screen at all.
   A general preservation claim is falsified by losing one timely qualifying
   exact key on the same trace. Count monotonicity requires a negative net
   difference over the same prefix, since other hints could replace that key. */
function temporalAudit(){
  "use strict"
  const expect=(v,m)=>{if(!v)throw new Error(m)}
  const total=a=>a.reduce((n,x)=>n+x,0)
  const cmp=(a,b)=>(b.rank-a.rank)||(a.key<b.key?-1:a.key>b.key?1:0)
  function row(mint,p={}) {
    const r={mint,pool:"pool",issuer:mint,venue:"Raydium",rank:1,weak:false,
      blocked:false,canonical:true,quoteCanonical:true,flag:false,kind:"market",
      migration:"unknown",
      age:10,received:0,gone:false,work:1,proof:"unknown",...p}
    r.key=JSON.stringify([r.mint,r.pool])
    return r
  }
  const pump=(mint,p={})=>row(mint,{venue:"PumpSwap",...p})
  const dead=(mint,p={})=>row(mint,{blocked:true,...p})
  const hintAt=(x,time=0)=>{
    const age=x.kind==="market"?x.age:x.quoteAge
    return x.venue==="PumpSwap"&&x.canonical&&x.quoteCanonical&&!x.flag&&
      x.received<=0&&Number.isFinite(age)&&age>=0&&age+time<=90&&
      (x.kind==="market"||x.quoteReceipt<=0)&&
      ["unknown","clean"].includes(x.migration)
  }
  const hint=x=>hintAt(x)
  const fresh=(x,t=0)=>x.canonical&&x.quoteCanonical&&!x.flag&&Number.isFinite(x.age)&&x.age>=0&&
    x.received<=0&&x.received>=-x.age&&
    (x.kind==="market"?x.age+t<=90:x.kind==="discovery"?x.age+t<=120:false)
  const cycle=(base,left=[],permit=true)=>({base,left,permit})
  const init=seeds=>({hist:[seeds.map(x=>x.key)],blocked:{}})
  function at(t,c,s,policy,cfg){
    const knownFailure=x=>(s.blocked[x.mint]||0)>=t
    const base=c.base.map(x=>knownFailure(x)?{...x,flag:true}:x)
    const keys=new Set(base.map(x=>x.key))
    expect(keys.size===3,"exactly three distinct base seats")
    const seen=x=>s.hist.some(h=>h.includes(x.key))
    const repeated=base.findIndex(x=>x.blocked&&seen(x)&&!x.protected)
    const weak=base.findIndex(x=>x.weak&&!x.protected)
    const targetFirst=cfg.removeSecond&&policy==="parked"
      ?base.findIndex((x,i)=>i>repeated&&x.blocked&&seen(x)&&!x.protected):-1
    const target=policy==="legacy"&&weak>=0?weak:targetFirst>=0?targetFirst:
      repeated>=0?repeated:cfg.weakFallback?weak:-1
    const offered=c.left.filter(x=>!keys.has(x.key)&&!knownFailure(x)&&fresh(x)).sort(cmp)
    const candidate=c.permit&&target>=0&&(repeated>=0||cfg.weakFallback)?offered[0]:null
    // Withdrawal or expiry at commitment restores the original three, no second draw.
    const commit=candidate&&!candidate.gone&&fresh(candidate,cfg.delay||0)
    const seats=base.slice()
    if(commit)seats[target]=candidate
    let time=cfg.delay||0
    const next={...s.blocked},finished=[],proved=[],times=[]
    let delivered=0
    for(const x of seats){
      const completion=(cfg.parallel?(cfg.delay||0):time)+x.work
      if(cfg.skipLate&&completion>(cfg.deadline??Infinity)){times.push(null);continue}
      time=completion
      times.push(time)
      if(time>(cfg.deadline??Infinity)||!fresh(x,time))continue
      finished.push(x)
      if(hintAt(x,time))delivered++
      if(x.proof==="issuer-warning"&&cfg.failCarry>0)next[x.mint]=t+cfg.failCarry
      if(hintAt(x,time)&&x.proof==="all-pass"&&x.migration==="clean")proved.push(x)
    }
    const update=cfg.history==="completed"?finished:cfg.history==="selected"?seats:base
    return {state:{blocked:next,hist:[...s.hist,update.map(x=>x.key)].slice(-9)},
      seats,times,repeat:repeated,proposal:candidate?.key||null,
      commit:commit?candidate.key:null,hints:seats.filter(hint).length,
      timed:delivered,proofFixtures:proved.length,
      venues:new Set(seats.map(x=>x.venue)).size}
  }
  function aggregate(a){
    const all=a.flatMap(x=>x.seats), issuers=new Map()
    for(const x of all)issuers.set(x.issuer,(issuers.get(x.issuer)||0)+1)
    const sizes=[...issuers.values()].sort((x,y)=>y-x)
    return {hints:total(a.map(x=>x.hints)),timelyHints:total(a.map(x=>x.timed)),
      proofFixtures:total(a.map(x=>x.proofFixtures)),venuemass:total(a.map(x=>x.venues)),
      unique:new Set(all.map(x=>x.key)).size,
      uniqueHints:new Set(all.filter(hint).map(x=>x.key)).size,
      issuers:sizes.length,hhi:[total(sizes.map(n=>n*n)),all.length**2],
      topTwo:[total(sizes.slice(0,2)),all.length]}
  }
  function replay(tape,seeds,cfg={}){
    let l=init(seeds),p=init(seeds)
    const legacy=[],parked=[],trace=[]
    for(let n=0;n<tape.length;n++){
      const t=n+1,c=tape[n], run=(s,a)=>at(t,c,s,a,cfg)
      const ll=run(l,"legacy"),pl=run(l,"parked"),lp=run(p,"legacy"),pp=run(p,"parked")
      // Cross evaluations never update either arm's state.
      expect(pl.hints>=ll.hints&&pp.hints>=lp.hints,"local comparison")
      const fmt=r=>({keys:r.seats.map(x=>x.key),candidate:r.proposal,
                     committed:r.commit,times:r.times,timely:r.timed,repeat:r.repeat})
      trace.push({t,hintsLL_PL_LP_PP:[ll.hints,pl.hints,lp.hints,pp.hints],
        direct:pl.hints-ll.hints,history:pp.hints-pl.hints,
        L:fmt(ll),P:fmt(pp)})
      l=ll.state;p=pp.state
      legacy.push(ll);parked.push(pp)
    }
    const L=aggregate(legacy),P=aggregate(parked)
    const direct=total(trace.map(x=>x.direct)),history=total(trace.map(x=>x.history))
    expect(P.hints-L.hints===direct+history,"telescoping")
    return {L,P,direct,history,trace}
  }

  // Same raw inputs on each clock. First proof fails, later states could pass.
  const R=dead("R"), X=row("X"), Z=row("Z")
  const W0=pump("W",{weak:true,proof:"issuer-warning"})
  const W1=pump("W",{weak:true,proof:"all-pass",migration:"clean"})
  const tape=[cycle([W0,R,Z],[X]),...Array.from({length:3},()=>cycle([W1,R,Z]))]
  const failures=replay(tape,[R],{failCarry:2})
  const noCarry=replay(tape,[R],{failCarry:0})
  expect(failures.L.hints===3&&failures.P.hints===2&&failures.direct===1&&
         failures.history===-2,"temporary failures")
  expect(noCarry.L.hints===3&&noCarry.P.hints===4,"control with no carry")
  // Repeat history is either all raw base sightings or selected seats.
  const continued=Array.from({length:12},(_,n)=>cycle(
    [row("W",{weak:true}),R,Z],[pump("P"+(n+1))]))
  const selected=replay(continued,[R],{history:"selected"})
  const raw=replay(continued,[R],{history:"raw"})
  expect(selected.L.hints===12&&selected.P.hints===11&&
         selected.trace[9].P.repeat===-1&&selected.direct===0,"check history")
  expect(raw.L.hints===12&&raw.P.hints===12,"raw history")
  const cut=continued.map((c,i)=>i===8?cycle(c.base):c)
  const missingReserve=replay(cut,[R],{history:"selected"})
  expect(missingReserve.L.hints===11&&missingReserve.P.hints===11&&
         missingReserve.trace[9].P.repeat===1,"fallback refreshes repeat")
  // Common timing cap. Actual hint delivery and pre-service hints are distinct.
  const fast=dead("R",{work:0})
  const service=Array.from({length:4},(_,i)=>cycle([
    pump("W",{weak:true,work:6,age:85}),fast,pump("H"+i,{work:2,age:85})
  ],[pump("P"+i,{work:2,age:85})]))
  const serial=replay(service,[fast],{deadline:5})
  const longDeadline=replay(service.map(c=>cycle(c.base.map(x=>({...x,age:5})),
    c.left.map(x=>({...x,age:5})))),[fast],{deadline:10})
  expect(serial.L.timelyHints===8&&serial.P.timelyHints===0,
    "serial timing")
  expect(longDeadline.L.timelyHints===8&&longDeadline.P.timelyHints===12,"synchronized slack")
  // Five separate mints from one issuer, with a second blocked key from that issuer.
  const A=dead("RA",{issuer:"A"}), B=dead("RB",{issuer:"B"})
  const panel=Array.from({length:5},(_,i)=>cycle([
    A,B,pump("W"+i,{weak:true,issuer:"B"})
  ],[row("D"+i,{issuer:"C"+i})]))
  const concentration=replay(panel,[A,B])
  expect(concentration.P.hints===5&&concentration.L.hints===0&&
         concentration.P.hhi[0]===105&&concentration.L.hhi[0]===55&&
         concentration.P.issuers===6&&concentration.L.issuers===7,"issuer overlap")
  const lossVenue=Array.from({length:5},(_,i)=>cycle([
    pump("A"),pump("B",{weak:true}),R
  ],i===4?[]:[row("Y",{age:95}),pump("C",{issuer:"A"})]))
  const venues=replay(lossVenue,[R])
  expect(venues.L.venuemass===10&&venues.P.venuemass===6,"venue concentration")
  // Boundary checks. A different exact pool for a shared mint is not a duplicate.
  const x=pump("A-1",{age:90}),y=pump("a-1",{kind:"discovery",age:120})
  const q=(left,permit=true)=>cycle([W1,R,Z],left,permit)
  const invalid=[pump("future",{received:1,rank:8}),pump("alias",{canonical:false,rank:9}),
                 pump("flag",{flag:true,rank:10}),W1]
  const edges=[q([...invalid,y,x]),q([x,y]),q([y]),q([{...x,age:91},{...y,age:121}]),
    q([{...x,gone:true},y]),q([]),q([pump("W",{pool:"another"})]),q([x],false)]
  const tie=replay(edges,[R])
  const got=tie.trace.map(a=>a.P.committed)
  expect(JSON.stringify(got)===JSON.stringify([x.key,x.key,y.key,null,null,null,
      pump("W",{pool:"another"}).key,null]),"lexical and age boundaries")
  expect(replay([q([x])],[R],{delay:1}).trace[0].P.committed===null,"expiry before swap")
  // Distinguish unavailable evidence, hard gates and policy-local history.
  const shortCarry=replay(tape,[R],{failCarry:1})
  const sharedFeed=replay(tape.map((c,i)=>i===1||i===2
    ?cycle(c.base.map(x=>x.mint==="W"?{...x,flag:true}:x),c.left):c),[R])
  expect(shortCarry.L.hints===3&&shortCarry.P.hints===3,"one-cycle warning")
  expect(sharedFeed.L.hints===1&&sharedFeed.P.hints===2,"shared warning eligibility")
  const poolChange=replay(tape.map((c,i)=>i===1||i===2
    ?cycle([pump("W",{pool:"other"}),pump("V",{issuer:"W"}),Z]):c),[R],{failCarry:2})
  expect(poolChange.trace[1].hintsLL_PL_LP_PP.join()==="2,2,1,1","issuer notice belongs to mint")
  const fallback=replay(continued,[R],{history:"selected",weakFallback:true})
  expect(fallback.P.hints===12&&fallback.P.venuemass===24,"weak fallback eliminates lost offer")
  const concurrent=replay(service,[fast],{deadline:5,parallel:true})
  const skipLate=replay(service,[fast],{deadline:5,skipLate:true})
  expect(concurrent.L.timelyHints===8&&concurrent.P.timelyHints===8&&
         skipLate.L.timelyHints===8&&skipLate.P.timelyHints===8,"service assumptions")
  const secondBlocked=replay(panel,[A,B],{removeSecond:true})
  expect(secondBlocked.P.hhi[0]===55&&secondBlocked.P.venuemass===concentration.P.venuemass,
         "same breadth and different concentration")
  expect(hint(pump("zero",{age:0,received:0}))&&hint(x)&&!hint(y)&&fresh(y)&&
         hint({...y,quoteAge:90,quoteReceipt:0}),"distinct hint and admission clocks")
  for(const bad of [{age:91},{age:-1},{age:null},{quoteCanonical:false},{canonical:false},
                    {migration:"issue"},{flag:true},{received:1},{venue:"Raydium"}]){
    expect(!hint(pump("bad",bad)),"hint veto")
  }
  const missingProof=replay([cycle([pump("A",{proof:"holder-fail"}),
    pump("B",{proof:"unknown"}),pump("C",{proof:"all-pass",migration:"clean"})])],[])
  expect(missingProof.P.hints===3&&missingProof.P.proofFixtures===1,
    "not every hint is cleared")
  return {syntheticOnly:true,failures,noCarry,shortCarry,sharedFeed,poolChange,selected,raw,
    missingReserve,fallback,serial,concurrent,skipLate,longDeadline,concentration,
    secondBlocked,venues,tie,missingProof}
}
temporalAudit()
