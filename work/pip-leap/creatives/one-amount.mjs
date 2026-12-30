function prove() {
  // Synthetic, all values in integer micro-USDC at par or explicitly named lamports.
  const lo=420000, hi=723662, k=500000, Q=k*k, D=0, native=100000
  const ok=x=>{ if(!x) throw Error("Witness failed") }
  const max=Math.min(hi,Math.floor((820000000-(D+50000)*100)/1000))
  ok(max===hi && native>=D+100000)
  // c is ONE benchmark. Changing c below creates a separate numerical fixture.
  function test(c) {
    const minimal=p=>p+c-1+(p===k?2:p===k+1?1:0)
    const smooth=p=>p+c+1-Math.floor(((c+1)*(p-k)**2+Q-1)/Q)
    const local=[k-1,k,k+1,k+2].map(p=>[p,minimal(p),minimal(p)-p-c])
    ok(local.map(r=>r[2]).join()==="-1,1,0,-1")
    const examine=Y=>{
      let prev=0,wins=0,ties=0,first=null
      for(let p=lo;p<=hi;p++) {
        const y=Y(p)
        ok(Number.isSafeInteger(y) && y>=prev)
        prev=y
        if (y>p+c) {wins++; first??=p}
        if (y===p+c) ties++
      }
      const probes=[lo,Math.floor((lo+hi)/2),hi].map(p=>Y(p)-p-c)
      ok(first===k && wins===1 && probes.every(x=>x<0))
      return {wins,ties,first,probes}
    }
    const tiny=examine(minimal), curve=examine(smooth)
    ok(tiny.ties===1 && curve.ties===(c===12800 ? 8838:9364))
    // Check possible completions at every amount, allowing only k to vary in support.
    function result(support,funds) {
      if(funds<D+100000) return "BLOCKED"
      let uncertain=false
      for(let p=lo;p<=max;p++) {
        const status=p===k?support:"verified"
        if(status==="absent" || minimal(p)<=p+c) continue
        if(status==="verified") return "YES"
        uncertain=true
      }
      return uncertain?"UNKNOWN":"NO"
    }
    ok(result("verified",99999)==="BLOCKED")
    ok(result("absent",100000)==="NO" && result("unresolved",100000)==="UNKNOWN")
    ok(result("verified",100000)==="YES")
    return {c,local,tiny,curve}
  }
  const H=207594, cap=662817
  const lockedGain=p=>Math.floor(2*H*p/1325635)
  ok((1521825+100000)*128===207593600)
  ok(lockedGain(cap)===H-1 && lockedGain(cap+1)===H)
  ok(1000*cap+(1521825+50000)*100===819999500)
  ok(1000*(cap+1)+(1521825+50000)*100===820000500)
  return {synthetic:true,amounts:hi-lo+1,hold:test(12800),payment:test(11400)}
}
console.log(JSON.stringify(prove(),null,2))
