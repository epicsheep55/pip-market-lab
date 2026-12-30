// Synthetic proof checks. No external input, no filesystem access and no actions.
function verifyBounds() {
  function assert(ok, message) { if (!ok) throw new Error(message) }
  const count = n => { let k = 0; while (n) { n &= n-1; ++k } return k }
  function cut(current, prior, capacity) {
    let best = count(current)
    for(let s=0; s < (1 << prior.length); ++s) {
      let keys=0, total=0
      for (let j=0; j<prior.length; ++j)
        if ((1<<j) & s) keys |= prior[j]
        else total += capacity[j]
      best = Math.min(best, count(keys & current) + total)
    }
    return best
  }
  function brute(current, prior, capacity) {
    if (!current) return 0
    const key = current & -current, other = current ^ key
    let best = brute(other, prior, capacity)
    for (let j=0; j<prior.length; ++j) {
      if (capacity[j] && (prior[j] & key)) {
        --capacity[j]
        best = Math.max(best,1+brute(other,prior,capacity))
        ++capacity[j]
      }
    }
    return best
  }
  const stats = {cutChecks:0,strongerThanSimple:0,worlds:0,unthrottledExcess:0,capTight:0,capConservative:0}
  for(let a=0;a<16;++a) for(let b=0;b<16;++b)
    for(let k=0;k<=3;++k) for(let m=0;m<=3;++m) {
      const M=cut(15,[a,b],[k,m])
      assert(M === brute(15,[a,b],[k,m]),'cut differs from assignment')
      ++stats.cutChecks
      if (M<Math.min(k+m,count(a|b))) ++stats.strongerThanSimple
    }
  assert(cut(511,[63,448,448],[3,3,3])===6,'nine keys bottleneck')
  assert(cut(511,[7,56,448],[3,3,3])===9,'nine keys unrestricted')
  assert(cut(511,[7,56,448],[3,3,1])===7,'nine keys seven')
  const fill=n=>Math.min(3,count(n))
  // First slate ABCD, baseline takes ABC and policy ABD. Reject masks at t0 only.
  // At decision t1 the policy observes only A, B, D. The evaluator checks against C afterward.
  for(let next=0;next<16;++next) for(let rej=0;rej<16;++rej) {
    const visible=rej & 11, shared=visible & 3
    const ref=fill(next & ~(rej & 7))
    const own=fill(next & ~visible)
    const floor=fill(next & ~(shared | 4))
    const cap=Math.min(own, floor)
    const alternativeRef=fill(next & ~((rej ^ 4) & 7))
    assert(Math.min(ref,alternativeRef)===floor,'wrong two-cycle floor')
    assert(cap<=ref && cap<=own,'policy exceeded baseline')
    ++stats.worlds
    if(own>ref) ++stats.unthrottledExcess
    if(cap===ref) ++stats.capTight
    else ++stats.capConservative
  }
  let cachedExcess=0, commonOnly=0
  const seats=(menu, blocked)=>{
    let roster=0
    for(let k=1; k<=8 && count(roster)<3; k<<=1) {
      if ((menu & k) && !(blocked & k)) roster |= k
    }
    return roster
  }
  for(let menu=0;menu<16;++menu) for(let reject=0;reject<16;++reject) {
    const base=seats(menu, reject&7)
    const alt=seats(menu, reject&11)
    if(count(alt & ~11)>count(base & ~7)) ++cachedExcess
    if(count(alt & ~3)>count(base & ~3)) ++commonOnly
  }
  assert(cachedExcess===66 && commonOnly===47,'cache identity')
  return {...stats,cachedExcess,commonOnly}
}

// Three cycles, four keys, deferrals last both remaining cycles.
// Only contemporaneous outcomes for attempted identities are visible.
// The evaluator holds the hidden masks. The policy never receives them.
function verifyReachability() {
  function assert(ok,msg) { if(!ok) throw Error(msg) }
  const count = n=>{ let k=0; while(n) {n&=n-1; ++k} return k }
  const first=(menu,k=3)=>{
    let take=0
    for(let key=1; key<=8 && k>0; key<<=1)
      if(menu&key) { take|=key; --k }
    return take
  }
  const advance=(possible, menu, ownAttempts, ownRejects)=>{
    const out=new Set()
    for(const old of possible) {
      const baseline=first(menu & ~old)
      const missing=baseline & ~ownAttempts
      const commonRejects=baseline & ownRejects
      for(let subset=missing;;subset=(subset-1)&missing) {
        out.add(old | commonRejects | subset)
        if(!subset) break
      }
    }
    return out
  }
  const choose=(possible,menu,ownBlocked)=>{
    let least=3
    for(const blocked of possible)
      least=Math.min(least,count(menu & ~blocked))
    return first(menu & ~ownBlocked, least)
  }
  const totals={worlds:0,exactEveryCycle:0,actualShortage:0,strictGainVsAllHidden:0,missedByStaticReplay:0}
  for(let r0=0;r0<16;++r0) for(let m1=0;m1<16;++m1)
    for(let r1=0;r1<16;++r1) {
      const obs0=r0&11
      const paths1=advance(new Set([0]),15,11,obs0)
      const own1=choose(paths1,m1,obs0)
      const obs1=own1&r1
      const paths2=advance(paths1,m1,own1,obs1)
      const true0=r0&7
      const reference1=first(m1 & ~true0)
      const true1=reference1&r1
      assert(paths1.has(true0) && paths2.has(true0|true1),'true history dropped')
      assert(count(own1)<=count(reference1),'cycle one excess')
      const ungated1=first(m1 & ~obs0)
      for(let m2=0;m2<16;++m2) {
        const own2=choose(paths2,m2,obs0|obs1)
        const ref2=first(m2 & ~(true0|true1))
        const stitched=choose(paths2,m2,obs0|(ungated1&r1))
        assert(count(own2)<=count(ref2),'cycle two excess')
        ++totals.worlds
        if(count(own1)===count(reference1) && count(own2)===count(ref2))
          ++totals.exactEveryCycle
        if(count(own2)<count(ref2)) ++totals.actualShortage
        if(count(own2)>0) ++totals.strictGainVsAllHidden
        if(own2!==stitched) ++totals.missedByStaticReplay
      }
    }
  return totals
}

console.log(JSON.stringify({bounds:verifyBounds(),reach:verifyReachability()}))

