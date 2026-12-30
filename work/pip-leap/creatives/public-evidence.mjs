function prove(){
  // Pure counterfactuals. All debits and receipts below are invented, final events.
  // The two observations describe market conditions, never a transaction result.
  const observed=Object.freeze({opening:0,reverseAt:17,principal:710000,illustration:724000})
  const p=710000, D=767350, F=50000, N=867350, cap=820000000
  const ok=x=>{if(!x) throw Error("Inconsistent synthetic event history")}
  const wallet=(n=N)=>({usdc:p,native:n,lock:0,inventory:0,claim:0,fees:0,external:0})
  function affordable(w,amount=p,mark=100,reuse=false) {
    const newD=reuse?0:D
    return w.inventory===0 && w.usdc>=amount && w.native>=newD+2*F &&
      (!reuse||w.lock===D) && amount*1000+(w.lock+newD+F)*mark<=cap
  }
  function fee(w){ok(w.native>=F);w.native-=F;w.fees+=F}
  function enter(w,failed=false) {
    ok(affordable(w))
    fee(w)
    if(failed) return // Atomic failure, no asset or lock transfer.
    w.usdc-=p; w.native-=D; w.lock=D; w.inventory=1
  }
  function exit(w,result) {
    ok(w.inventory===1)
    if(result==="unsubmitted") return
    fee(w)
    if(result==="failed") return
    ok(result==="sold")
    w.inventory=0
    w.claim=724000 // Explicitly stipulated separate evidence, never taken from observed.
  }
  const release=w=>{ok(w.claim===724000);w.usdc+=w.claim;w.claim=0}
  function audit(w,n=N) {
    ok(w.native+w.lock+w.fees===n && w.usdc>=0 && !(w.inventory && w.claim))
    const base=1000*p+128*n
    // Physical free balances. A live reservation must additionally be withheld.
    const cash=(w.usdc-w.external)*1000+w.native*128
    return {freeGap:(cash-base)/1000,markedGap:w.inventory?null:
      (cash+1000*w.claim+128*w.lock-base)/1000}
  }
  // Neither world submits at or after zero. Prior failure had no committed pool effect.
  const noAttempt=wallet(),priorFailure=wallet()
  enter(priorFailure,true)
  const first=[noAttempt,priorFailure].map(w=>({observed,canFund:affordable(w),...audit(w)}))
  ok(first[0].canFund && !first[1].canFund && first[1].markedGap===-6400)
  ok(priorFailure.usdc===p && priorFailure.lock===0 && priorFailure.inventory===0)
  ok(!affordable(priorFailure,420000) && !affordable(wallet(N-1)))
  for(const delta of [-1,0,1]) {
    const n=N+F+delta,w=wallet(n)
    enter(w,true)
    ok(affordable(w)===(delta>=0)) // No automatic retry is performed.
  }
  // The second public snapshot precedes all of these alternative exits.
  function branch(result,settled=false,external=0) {
    const w=wallet()
    enter(w)
    exit(w,result)
    if(settled) release(w)
    w.usdc+=external; w.external=external
    return {...w,...audit(w)}
  }
  const absent=branch("unsubmitted"),failed=branch("failed"),
    pending=branch("sold"),paid=branch("sold",true),outside=branch("failed",false,724000)
  ok(absent.native===F && failed.native===0 && absent.inventory===failed.inventory)
  ok(pending.freeGap===failed.freeGap && pending.claim===724000 && failed.inventory===1)
  ok(pending.markedGap===paid.markedGap && paid.markedGap===1200 && paid.freeGap===-97020.8)
  ok(paid.usdc===outside.usdc && paid.native===outside.native && paid.lock===outside.lock)
  ok(outside.inventory===1 && outside.freeGap===-821020.8 && outside.markedGap===null)
  // Extra prefunded reserve in this separate timing test only. No new order is placed.
  function later(at,seen) {
    const w=wallet(N+2*F)
    enter(w);exit(w,"sold")
    if(at<100 && seen<100) release(w)
    const amount=700000
    ok(amount*1000+(D+2*F)*128<=cap)
    return {at,seen,knownStable:w.usdc,canFund:affordable(w,amount,128,true)}
  }
  const clocks=[later(99,99),later(99,101),later(101,101)]
  ok(clocks[0].canFund && !clocks[1].canFund && !clocks[2].canFund)
  return {synthetic:true,first,absent,failed,pending,paid,outside,clocks}
}
console.log(JSON.stringify(prove(),null,2))
