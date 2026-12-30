// Pure synthetic checks. Fees valued at each leg's mark, retained deposit at entry.
// Amounts in USDC micros and native lamports. One micro-USD has K fixed subunits.
// These illustrative marks fit exactly. For finer marks, expand denominators first.
const K=1000000n, P=723662n, cap=820000n*K, stress=767350n
const par={q:K,v:61290n}, move={q:K,v:61300n}
const min=(a,b)=>a<b?a:b
let tests=0
function verify(x) { if (!x) throw Error('Fixture '+(tests+1)+' failed'); ++tests }
function valid(...args) {
  if (args.some(x=>typeof x!=='bigint'||x<0n)) throw Error('Nonnegative integers required')
}
function marks(m) {valid(m.q,m.v); if(!m.q||!m.v) throw Error('Nonpositive mark')}
// A is entry mark, Z is sale mark. B is exact after-embedded-cost sale atoms.
// L is newly unavailable setup in lamports, F is charged on each leg.
// N is separately available native after any guard. null N means funding unverified.
function ledger(B,A,Z,L,F,N=null) {
  valid(L,F)
  if (N!==null) valid(N)
  if (!A) return {state:'missing entry mark'}
  marks(A)
  const opening=P*A.q+(L+F)*A.v
  const native=L+2n*F
  const firstFits=opening<=cap
  const reserved=N===null?null:N>=native
  const base={opening,native,firstFits,reserved}
  if (B===null || !Z) return {...base,state:'unpriced'}
  valid(B); marks(Z)
  const gross=B*Z.q-P*A.q
  const atZero=gross-L*A.v
  const pair=A.v+Z.v
  const net=atZero-F*pair
  const hurdle=P*A.q+L*A.v+F*pair
  const flatOrBetter=(hurdle+Z.q-1n)/Z.q
  const strictlyPositive=hurdle/Z.q+1n
  // Maximum fee from the price alone. null and 0 are different results.
  const maxEqual=atZero>0n?(atZero-1n)/pair:null
  const firstFeeCap=P*A.q+L*A.v>cap?null:(cap-P*A.q-L*A.v)/A.v
  const reserveCap=N===null||N<L?null:(N-L)/2n
  const fundedMax=[maxEqual,firstFeeCap,reserveCap].includes(null)?null:
    min(min(maxEqual,firstFeeCap),reserveCap)
  return {...base,state:'arithmetic only',gross,net,flatOrBetter,strictlyPositive,
    maxEqual,firstFeeCap,reserveCap,fundedMax}
}
// This comparison needs all eight 17-minute sales plus the separate long,
// and a common start lot and cost marks at shared endpoints. No cold setup.
function comparison(rows,long,F,reused) {
  valid(F)
  if (reused!==true || rows.length!==8 || !long || long.end!=='9b' ||
      long.start!=='2a' || long.B==null || !long.A || !long.Z || !long.asset ||
      !long.lot || long.sold!==long.lot) return null
  const same=(x,y)=>x.q===y.q && x.v===y.v
  let market=0n,fees=0n,extra=0n
  for (let k=0;k<8;k++) {
    const r=rows[k]
    if (!r || !r.A || !r.Z || r.B==null || r.asset!==long.asset ||
        !r.lot || r.sold!==r.lot || r.start!==(k+2)+'a' || r.end!==(k+2)+'b') return null
    valid(r.lot)
    const x=ledger(r.B,r.A,r.Z,0n,F)
    if (!x.firstFits) return null
    market+=x.gross
    fees+=F*(r.A.v+r.Z.v)
    if (k) extra+=F*r.A.v
    if (k<7) extra+=F*r.Z.v
  }
  if (long.lot!==rows[0].lot || !same(rows[0].A,long.A) || !same(rows[7].Z,long.Z)) return null
  const h=ledger(long.B,long.A,long.Z,0n,F)
  const marketDiff=market-h.gross
  const netDiff=market-fees-h.net
  if (netDiff!==marketDiff-extra) throw Error('Accounting mismatch')
  return {marketDiff,extra,netDiff}
}
const z=(B,L=0n,F=50000n,N=null,Z=par)=>ledger(B,par,Z,L,F,N)
verify(z(null).state==='unpriced' && z(null).reserved===null)
verify(z(P).maxEqual===null && z(P+1n).maxEqual===8n)
verify(z(770693n,stress).maxEqual===0n && z(770692n,stress).maxEqual===null)
verify(z(729791n).maxEqual===49999n && z(729791n).net===0n)
verify(z(729792n).maxEqual===50008n && z(729792n).net===K)
verify(z(729792n).fundedMax===null)
verify(z(724275n,0n,5000n).maxEqual===5000n)
verify(z(724274n,0n,5000n).maxEqual===4992n)
verify(z(776822n,stress).maxEqual===50000n && z(776822n,stress).net===118500n)
verify(z(776822n,stress,50001n).net===-4080n)
verify(z(776822n,stress,50000n,867349n).fundedMax===49999n)
verify(!z(776822n,stress,50000n,867349n).reserved)
verify(z(776822n,stress,50000n,867350n).reserved)
verify(z(1000000n).firstFeeCap===1571838n && z(1000000n,stress).firstFeeCap===804488n)
verify(z(729792n,0n,50000n,null,move).maxEqual===50004n)
verify(z(776823n,stress,50000n,null,move).maxEqual===50005n)
const usd=z(729792n,0n,50000n,null,{q:999800n,v:61310n})
verify(usd.net===-145958400n && usd.strictlyPositive===729938n && usd.maxEqual===48809n)
for (const L of [0n,stress]) for (const Z of [par,move,{q:K,v:61310n},{q:999800n,v:61310n}])
  for (const B of [P,P+1n,724275n,729791n,729792n,770693n,776822n,776823n,1000000n]) {
    const s=z(B,L,50000n,null,Z)
    const raw=f=>B*Z.q-(P*par.q+(L+f)*par.v+f*Z.v)
    if (s.maxEqual===null) verify(raw(0n)<=0n)
    else verify(raw(s.maxEqual)>0n && raw(s.maxEqual+1n)<=0n)
    verify(z(s.strictlyPositive,L,50000n,null,Z).net>0n)
    verify(z(s.strictlyPositive-1n,L,50000n,null,Z).net<=0n)
    verify(z(s.flatOrBetter,L,50000n,null,Z).net>=0n)
    verify(z(s.flatOrBetter-1n,L,50000n,null,Z).net<0n)
  }
// Full synthetic eight-start fixture with different exact lots at the final sale.
function makeRows(varied,B) {
  return Array.from({length:8},(_,i)=>{
    const lot=i?11738592n:12090592n
    const A=varied?{q:K,v:60000n+BigInt(i)*1000n}:par
    const Z=varied?{q:K,v:A.v+500n}:par
    return {asset:'toy',start:(i+2)+'a',end:(i+2)+'b',A,Z,lot,sold:lot,B}
  })
}
const h=(rows,B)=>({...rows[0],end:'9b',Z:rows[7].Z,B})
const rows=makeRows(true,733662n), long=h(rows,755662n)
verify(rows[0].lot/16n===long.B && rows[7].lot/16n===rows[7].B)
const r=comparison(rows,long,50000n,true)
verify(r.marketDiff===48000n*K && r.extra===44625n*K && r.netDiff===3375n*K)
verify(comparison(rows,long,5000n,true).netDiff===43537500000n)
verify(comparison(rows,long,50000n,false)===null)
verify(comparison(rows.slice(1),long,50000n,true)===null)
verify(comparison([{...rows[0],B:null},...rows.slice(1)],long,50000n,true)===null)
verify(comparison(rows,{...long,sold:long.lot-1n},50000n,true)===null)
verify(comparison(rows,{...long,asset:'other'},50000n,true)===null)
const flat=makeRows(false,729791n), terminal=h(flat,729791n)
verify(comparison(flat,terminal,50000n,true).netDiff===0n)
flat[1].B++
verify(comparison(flat,terminal,50000n,true).netDiff===K)
const opt=makeRows(false,724275n), optLong=h(opt,724275n)
verify(comparison(opt,optLong,5000n,true).netDiff===700000n)
opt[1].B--
verify(comparison(opt,optLong,5000n,true).netDiff===-300000n)
console.log(tests,'synthetic fee and comparison checks passed')
