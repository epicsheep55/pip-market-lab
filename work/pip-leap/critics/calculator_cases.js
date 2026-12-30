function calculatorChecks() {
  // Independent synthetic oracles, not a quote, a trade, or a check of live code.
  // Monetary integer unit = 10^-12 USD. USDC prices are integer parts per million.
  const unit=1000000000000n, par=1000000n, cap=820000000000n
  const deposits=1521825n, fee=50000n
  function assert(x,label){ if(!x) throw Error(label) }
  function lamports(n,cents=6129n) {return n*cents*10n}
  function costs(p, cents=6129n, fx=par, deposit=deposits) {
    return p*(fx>par?fx:par)+lamports(deposit+fee,cents)
  }
  function size(cents=6129n, fx=par, equity=828n*unit/100n) {
    const limit=equity/10n<cap? equity/10n:cap
    const available=limit-costs(0n,cents,fx)
    if(available<0n || fx<=0n || cents<=0n) throw Error("unsupported size")
    return available/(fx>par?fx:par)
  }
  function thresholds(c,f,fx=par) {
    if(fx<=0n || c<=0n || f<0n) throw Error("invalid test inputs")
    const v=fx<par?fx:par
    const opening=(85n*c+100n*f)/(100n*v)+1n
    const even=(c+f+v-1n)/v, profit=(c+f)/v+1n
    const net=r=>r*v-f
    assert(100n*net(opening)>85n*c && 100n*net(opening-1n)<=85n*c,"strict opening")
    assert(net(even)>=c && net(even-1n)<c,"nonnegative")
    assert(net(profit)>c && net(profit-1n)<=c,"positive")
    return [opening,even,profit]
  }
  function margin(p,cents=6129n) {
    // Sign of opening margin, multiplied by 100 in 10^-12 USD units.
    return 100n*((97n*p/100n)*par-lamports(fee,cents))-85n*costs(p,cents)
  }
  const p=size(), c=costs(p), f=lamports(fee)
  assert(p===723662n && c===819999154250n && f===3064500000n,"historical assumptions")
  assert(costs(p+1n)>cap && size(6129n,1000002n)===723661n,"FX sizing")
  assert(c+lamports(13n)<=cap && c+lamports(14n)>cap,"lamport boundary")
  const cases=[
    [c,f,par,[700064n,823064n,823064n]],
    [c,f,990000n,[707136n,831378n,831378n]],
    [c,f,1010000n,[700064n,823064n,823064n]],
    [cap,3000000000n,par,[700001n,823000n,823001n]]
  ]
  for (const [e,x,u,target] of cases)
    assert(thresholds(e,x,u).every((n,i)=>n===target[i]),"adjacent reverse threshold")
  assert(729791n*par-costs(p,6129n,par,0n)-f===0n,"fee convention")
  assert(97n*p/100n===701952n && 95n*p/100n===687478n,"floor receipts")
  assert(701952n*par-f>85n*c/100n && 687478n*par-f<85n*c/100n,"discount screens")
  assert(margin(707926n)<0n && margin(707927n)<0n && margin(707928n)>0n,"floored ceiling")
  assert(margin(707233n,6123n)>0n && margin(707234n,6123n)<0n,"rounding reversal")
  // Even ignoring the micro-USDC floor, .12 cap > .97 entry overhead + exit cost
  // is necessary for a feasible positive principal with the two accounts and par.
  const slack=s=>12n*cap-97n*costs(0n,s)-100n*lamports(fee,s)
  assert(margin(size(6248n),6248n)>0n && slack(6249n)<0n,"FX feasibility cliff")
  assert(3n*(deposits+2n*fee)===4865475n,"three fully distinct setups")
  return {principalMicro:Number(p),grossOpeningMicro:Number(cases[0][3][0]),
          grossNonnegativeMicro:Number(cases[0][3][1]),syntheticOnly:true}
}
console.log(JSON.stringify(calculatorChecks(),null,2))
