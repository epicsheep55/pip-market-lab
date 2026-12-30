// Synthetic dual-denomination reference, independent reset. No observed prices.
// 100000 units per USDC micro. Every WSOL atom is marked at 6129 units.
const K=100000n, V=6129n, P=723662n, F=50000n, W0=P*K/V
const budget=8280000n*K, cap=820000n*K
const min=(x,y)=>x<y?x:y
let tests=0
function check(ok) { if (!ok) throw Error('Failed synthetic condition '+(tests+1)); ++tests }
function valid(...xs) { if(xs.some(x=>typeof x!=='bigint'||x<0n)) throw Error('Invalid amount') }

// U spendable quote, N free native, W usable wrapped, R separately owned locked claim.
// Never include R or W again in N. The guard G and R are excluded from liquid sizing.
// D is the new gross setup. All new charges are reserved before either leg.
function endowment(side,U,N,W,R,G,D) {
  if (!['quote','wrapped'].includes(side)) throw Error('Invalid side')
  valid(U,N,W,R,G)
  if (D===null) return {setup:'unmeasured'}
  valid(D)
  const quote=side==='quote'
  const total=U*K+(N+W+R)*V
  const liquid=total-(G+R)*V
  const principal=quote?P*K:W0*V
  const wrap=quote?0n:W0-min(W,W0)
  const opening=principal+(D+F)*V
  const need=G+D+2n*F+wrap
  const denomination=quote?U>=P:true
  return {total,liquid,opening,need,wrap,
    conditional:denomination && total<=budget && N>=need && opening<=cap && 10n*opening<=liquid}
}
// Two independent uses of the same initial reserves, with no carry-over of mutations.
function model(a,x,y,f) {
  valid(a,x,y,f)
  if (!x || !y || f>500n) throw Error('Invalid reserves or retention')
  const net=a*f/500n
  const buy=y*net/(x+net)
  const offered=buy*f/500n
  const receipt=x*offered/(y+offered)
  const upper=f*f*x*a/(250000n*x+f*(500n+f)*a)
  return {buy,receipt,upper}
}
const G=1100000n, bridge=754475n, target=767350n, D=bridge+target
check(W0===11807178n && P*K-V*W0===6038n)
check(V*(W0+1n)-P*K===91n)
const q=endowment('quote',8175807n,1700000n,0n,0n,G,bridge)
check(q.total===budget && q.opening===77296827275n)
check(!q.conditional && q.need-1700000n===254475n)
check(endowment('quote',8175807n,1700000n,0n,0n,G,null).setup==='unmeasured')
check(endowment('quote',8129565n,1700000n,0n,bridge,G,0n).conditional)
check(endowment('quote',8175807n,1700000n,0n,bridge,G,0n).total>budget)
check(endowment('quote',8175807n,1700000n,0n,0n,G,500000n).conditional)
check(!endowment('quote',8175807n,1700000n,0n,0n,G,500001n).conditional)
const fresh=endowment('wrapped',7400000n,14600000n,0n,0n,G,D)
check(fresh.need===14529003n && fresh.wrap===W0)
// The native funds cover all debits, but this split exceeds the full balance.
check(!fresh.conditional && fresh.total>budget)
const freshFit=endowment('wrapped',7380000n,14600000n,0n,0n,G,D)
check(freshFit.conditional && freshFit.opening===81999909387n)
const reused=endowment('wrapped',7380000n,14600000n-W0-bridge,W0,bridge,G,target)
check(reused.conditional && reused.wrap===0n && reused.total===freshFit.total)
check(reused.opening===77375732112n)
check((cap/V)-W0-F===1521839n && (cap-P*K)/V-F===1521838n)
check((W0+F+D)*612901n>cap*100n)
check(W0+2n*F===11907178n && (P*K+V-1n)/V+2n*F===11907179n)

// An optimistic linear toy. A minimum receipt is not an actual deduction.
const A=P*499n/500n*K/V, L=A*997n/1000n
const back=a=>a*499n/500n*V/K
check(A===11783553n && L===11748202n)
check(back(L)===718607n && back(A)===720769n)
check(back(L)-P-6129n===-11184n && back(A)-P-6129n===-9022n)
check(A-L===35351n && back(A-L)*K<F*V)
check(back(L+1n)===back(L)) // same quote credit, still one unsupported sale atom at L
const X=6129000n, Y=100000000n
const qs=model(P,X,Y,499n), ns=model(W0,Y,X,499n)
check(qs.buy===10541401n && qs.receipt===583413n && qs.receipt-P-6129n===-146378n)
check(ns.buy===646082n && ns.receipt===9518882n && ns.receipt-W0-2n*F===-2388296n)
for (const r of [1n,10n,1000000n]) for (const f of [0n,498n,499n,500n])
  for (const [a,x,y] of [[P,X,Y],[W0,Y,X],[1n,X,Y],[2n,Y,X]]) {
    const {receipt,upper}=model(a,x*r,y*r,f)
    check(receipt<=upper && upper<a)
  }
// Opposing synthetic time marks. A price rise can hide a loss versus holding.
const finalNative=W0+60000n-2n*F
check(finalNative*6200n-W0*V===590309638n)
check((finalNative-W0)*6200n===-248000000n)
console.log(tests,'synthetic dual-denomination checks passed')
