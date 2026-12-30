function tickChecks() {
  // Conditional examples only. All price fields are in cents. No data reads.
  // Assumptions: majors, fresh complete observations, BTC healthy, approved
  // depths, trades and turnover floor. Only LAST moves. Direction is frozen.
  function assert(ok, why) { if (!ok) throw new Error(why) }
  function evaluate(row, delta) {
    const {p,l,h,v,s,t,dir,vol=true}=row, c=p+delta
    if (!(l<=c && c<=h)) return null
    const risk=100*(h-l)<=14*v
    const liquidity=20000*2<=5*2*p && Math.abs(c-p)*10000<=15*p
    const votes=[risk,liquidity,vol,true,dir,100*(c-l)>=55*(h-l),
      c>v,100*(c-l)<=6*l,true,true,
      c>s && 1000*(c-s)<=12*s,c>t && 1000*(c-t)<=24*t]
    const yes=votes.filter(Boolean).length
    return {yes,pass:yes>=10 && risk && liquidity}
  }
  const high={p:10000,l:9900,h:10000,v:9940,s:9980,t:9960,dir:true}
  const low={p:10000,l:10000,h:10005,v:10000.2,s:10000,t:10000,dir:false}
  const stable={...high,h:10050}
  const down={...stable,v:9999,s:9999,t:9999}
  const leap={...stable,l:9940,h:10040,v:10000,s:10000,t:10000,vol:false}
  const check=(r,d)=>evaluate(r,d)?.yes
  assert(check(leap,0)===8 && check(leap,1)===11, "missed promotion")
  assert(check(low,0)===7 && check(low,1)===10, "low promotion")
  assert(check(down,0)===12 && check(down,-1)===9, "interior loss")
  const rows=[down,...Array(9).fill(stable),...Array(8).fill(high),...Array(8).fill(low)]
  function totals(d, common) {
    const eligible=rows.filter(r=>evaluate(r,d) && (!common || evaluate(r,-d)))
    return [eligible.filter(r=>evaluate(r,d).pass!==evaluate(r,0).pass).length,eligible.length]
  }
  const pairs=[totals(-1,false),totals(1,false),totals(-1,true),totals(1,true)]
  assert(JSON.stringify(pairs)==="[[1,18],[8,18],[1,10],[0,10]]","support reversal")
  const midpoint=(99.99+100.01)/2
  const floatDist=c=>Math.abs(c-midpoint)*10000/midpoint
  const exactDistance=cents=>Math.abs(cents-10000)
  assert(exactDistance(10015)===15 && floatDist(100.15)>15,"binary64 boundary")
  assert(floatDist(100.14)<15 && floatDist(100.16)>15,"neighboring ticks")
  assert(1+1e-18===1 && 1-1e-18===1,"no representable change")
  return {ownSupportDownUp:pairs.slice(0,2),commonSupportDownUp:pairs.slice(2),
          exactBps:exactDistance(10015),binary64Bps:floatDist(100.15),
          nObservedWindows:rows.length,additionalUnobserved:10}
}
console.log(JSON.stringify(tickChecks(),null,2))
