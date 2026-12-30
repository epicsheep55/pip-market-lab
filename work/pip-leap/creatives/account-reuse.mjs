function prove() {
  // One integer unit is 0.00001 micro-USD. USDC = 1 USD, SOL = 61.29 USD.
  const U = 100000, L = 6129, D = 1521825, N = 1761825, C = 820000 * U
  const fee = {A:100000, B:120000}, mark = (s,n) => U*s + L*n
  const ok = x => { if (!x) throw Error("Synthetic ledger assertion failed") }
  const micro = x => x / U
  // Alternative worlds, never concurrent. Unknown receipts do not authorize a debit.
  function run(route, {p = 710000, proof = 29, cash = 29, initialCredit = p+11000,
      secondGross = 11000, firstGross = 11000, disposition = "success"} = {}) {
    const f = fee[route], first = p + firstGross, start = mark(p,N)
    const ticket = mark(p,D+f)
    ok(start < C && ticket < C && N >= D+f && initialCredit >= 0)
    // First round closes at 17. Stable proceeds are either free or pending.
    let native = N-D-f, free = cash < 30 ? Math.min(first,initialCredit) : 0
    let pending = first-free
    const reuse = proof < 30
    const nativeRequired = f + (reuse ? 0 : D)
    const footprint = mark(p,D + nativeRequired)
    const allowed = free >= p && native >= nativeRequired && footprint < C
    let charged = f, state = "pre-veto", count = 1, parked = null
    if (allowed) {
      ok(reuse && mark(p,D+charged+f) < C)
      if (disposition === "unknown")
        return {state:"unresolved", reservedStable:p, reservedNative:f, gain:null}
      if (disposition === "failure") {
        // Independently confirmed no asset transfer, only a half-round fee.
        charged += f/2
        native -= f/2
        state = "paid-no-fill"
      } else {
        ok(disposition === "success")
        free -= p
        parked = free
        charged += f
        native -= f
        pending += p + secondGross
        state = "settled"
        count++
      }
    }
    // Audit after all stipulated late credits clear. Locked capital remains unavailable.
    const stable = free+pending, gain = mark(stable,native+D)-start
    ok(native >= 0 && charged+native+D === N)
    ok(gain === U*(firstGross+(count===2 ? secondGross : 0))-L*charged)
    return {state,count,stable,native,locked:D,parked,fee:charged,
      firstTicket:micro(ticket),shortNative:Math.max(0,nativeRequired-(N-D-f)),
      gain, net:micro(gain), spendableChange:micro(gain-L*D)}
  }
  const A1=run("A",{proof:31}), A2=run("A"), B2=run("B")
  ok(A1.state==="pre-veto" && A1.shortNative===1481825)
  ok(A1.gain-B2.gain===-241940000 && A2.gain-B2.gain===245160000)
  ok(A1.stable===721000 && A2.stable===732000 && B2.stable===732000)
  ok(A2.parked===11000 && A2.native===40000 && B2.native===0)
  ok(mark(710000,2*D+fee.A)>C)
  const margins={}, shared={}, both={}
  for (let a=0;a<4;a++) for(let b=0;b<4;b++) {
    const flags=i=>({cash:i&1?29:31,proof:i&2?29:31})
    const x=run("A",flags(a)), y=run("B",flags(b)), key=micro(x.gain-y.gain)
    const add = o => {o[key]=(o[key]||0)+1}
    add(margins)
    if ((a&1)===(b&1)) add(shared)
    if (a===b) add(both)
  }
  ok(margins[1225.8]===9 && margins[6096.8]===3 && margins[-2419.4]===3 && margins[2451.6]===1)
  ok(shared[-2419.4]===1 && !both[-2419.4])
  ok(run("A",{initialCredit:709999}).count===1 && run("A",{initialCredit:710000}).count===2)
  ok(run("A",{cash:31}).count===1 && run("A",{proof:30}).count===1)
  const fail=run("A",{disposition:"failure"}), unknown=run("A",{disposition:"unknown"})
  ok(fail.net===1806.5 && unknown.gain===null)
  ok(run("B",{secondGross:8580}).gain < A1.gain && run("B",{secondGross:8581}).gain > A1.gain)
  ok(run("A",{secondGross:8548}).gain < B2.gain && run("A",{secondGross:8549}).gain > B2.gain)
  // Stricter interpretation counting even parked profits, through terminal audit.
  const low = [run("A",{p:702000,proof:31}),run("B",{p:702000}),run("A",{p:702000})]
  ok(low[0].net < low[1].net && low[1].net < low[2].net)
  ok(low.every(x=>mark(702000,N)+x.gain<C))
  return {synthetic:true,opening:micro(mark(710000,N)),A1,A2,B2,margins,shared,both,
    failure:fail.net,unresolved:unknown.gain,lowerPrincipalPeak:micro(mark(702000,N)+low[2].gain)}
}
console.log(JSON.stringify(prove(), null, 2))
