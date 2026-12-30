// Full paired timing gate. Supersedes the window-only sensitivity in holding_clock.mjs.
// All figures are invented. This checks timing and arithmetic, never eligibility.
// No live or saved data read. Times are integral microseconds relative to start target.
const K=1000000n, P=723662n, A=0n, Z=1020n*K
const accepts=(use,target)=>typeof use==='bigint' && use>=target-60n*K && use<target+92n*K
function validPair(a,b){
  return accepts(a,A) && accepts(b,Z) && b-a>=900n*K && b-a<=1140n*K
}
let tests=0
function check(ok){if(!ok)throw Error('Synthetic test '+(tests+1)+' failed');++tests}
const sign=x=>x>0n?1:x<0n?-1:0
// USDC amounts in micros. Marks in millionths of a micro-USD per atom.
// Retained deposit valued once at opening. Fee valuation uses independent event marks.
const fixed={q:K,v:61290n}
function pair(y0,y1,entry=fixed,later=fixed,fee=50000n,deposit=0n) {
  if ([y0,y1,entry?.q,entry?.v,later?.q,later?.v].some(x=>x==null)) return null
  const common=P*entry.q+(fee+deposit)*entry.v
  const immediate=y0*entry.q-common-fee*entry.v
  const delayed=y1*later.q-common-fee*later.v
  const delta=y1*later.q-y0*entry.q-fee*(later.v-entry.v)
  check(delayed-immediate===delta)
  return {immediate,delayed,delta,change:sign(delayed)-sign(immediate)}
}
// Pricing comparability in this fixture is a necessary evidence test only.
// The two alternative reversals consume the single original buy quantity separately.
function result(buy,i,d) {
  if (!buy || !i || !d || !buy.bank || !buy.id || !buy.asset || buy.spend!==P || typeof buy.credit!=='bigint' || buy.credit<=0n ||
      !validPair(buy.time,d.time) || i.bank!==buy.bank ||
      i.time!==buy.time || !i.reset || !d.reset) return null
  for(const row of [i,d]) {
    if (!row.bank || typeof row.time!=='bigint' || row.side!=='sell' || row.origin!==buy.id ||
        row.asset!==buy.asset || row.amount!==buy.credit ||
        !row.epochConfirmed || row.output==null || !row.mark) return null
  }
  return pair(i.output,d.output,i.mark,d.mark)
}
for(const t of [A,Z]) {
  check(!accepts(t-60n*K-1n,t));check(accepts(t-60n*K,t))
  check(accepts(t+92n*K-1n,t));check(!accepts(t+92n*K,t))
}
let minLag=9999,maxLag=0,paired=0
for(let a=-60;a<92;a++)for(let b=-60;b<92;b++){
  const lag=1020+b-a
  check(lag>868 && lag<1172)
  const both=validPair(BigInt(a)*K,Z+BigInt(b)*K)
  check(both===(Math.abs(b-a)<=120))
  if (both) paired++
  minLag=Math.min(minLag,lag);maxLag=Math.max(maxLag,lag)
}
check(minLag===869 && maxLag===1171 && paired===22112)
check(validPair(60n*K,960n*K) && !validPair(60n*K+1n,960n*K))
check(validPair(-60n*K,1080n*K) && !validPair(-60n*K,1080n*K+1n))
check(!validPair(91n*K,960n*K) && !validPair(-60n*K,1111n*K))
check(!validPair(92n*K,Z+92n*K) && !validPair(-61n*K,Z-61n*K))
const buy={id:'toy-a',asset:'toy-W',time:60n*K,bank:1,spend:P,credit:10000000n}
const imm={bank:1,time:buy.time,amount:buy.credit,origin:buy.id,asset:buy.asset,side:'sell',reset:true,
  epochConfirmed:true,mark:fixed,output:723661n}
const del={...imm,bank:2,time:960n*K,output:729792n}
check(result({...buy,time:91n*K},{...imm,time:91n*K},del)===null)
check(result({...buy,time:-60n*K},{...imm,time:-60n*K},{...del,time:1111n*K})===null)
const ok=result(buy,imm,del)
check(ok.immediate===-6130n*K && ok.delayed===K && ok.delta===6131n*K && ok.change===2)
for(const edit of [{time:1112n*K},{time:960n*K-1n},{amount:buy.credit+1n},
      {origin:'other'},{asset:'other'},{side:'buy'},{output:null},{bank:null},
      {epochConfirmed:false},{mark:null},{reset:false}])check(result(buy,imm,{...del,...edit})===null)
check(result(buy,{...imm,reset:false},del)===null)
check(result(buy,{...imm,bank:2},del)===null)
check(result(buy,imm,null)===null)
check(result({...buy,id:null},{...imm,origin:null},{...del,origin:null})===null)
check(result({...buy,asset:null},{...imm,asset:null},{...del,asset:null})===null)
check(result(buy,imm,{...del,mark:{q:K,v:61310n}}).delayed===0n)
check(result(buy,imm,{...del,mark:{q:K,v:61320n}}).delayed===-K/2n)
check(pair(723661n,729792n,fixed,{q:999800n,v:61310n}).delayed===-145958400n)
check(pair(723661n,729792n,fixed,fixed,50000n,767350n).delayed===-47029881500n)
check(pair(723661n,776822n,fixed,fixed,50000n,767350n).delayed===118500n)
check(ok.delayed-16n*fixed.v===19360n && ok.delayed-17n*fixed.v===-41930n)
// Independent finite constant-product reversals. The endpoint does not inherit buy mutation.
const x=7236620n,y=110000000n,q=y*P/(x+P)
const reverse=x2=>x2*q/(y+q)
check(q===10000000n && reverse(x)===603051n)
check(reverse(8757503n)===729791n && reverse(8757504n)===729792n)
// A changed transfer epoch preserves sender debit but changes vault credit.
const old=997000n*999n/1000n,now=997000n*998n/1000n
check(old===996003n && now===995006n)
check(old*733400n/K===730468n && now*733400n/K===729737n)
check(now*733454n/K===729791n && now*733455n/K===729792n)
// The same delayed price applied to a fresh buy amount can create a spurious gain.
const floorPrice=n=>n*72979196n/(11910000n*100n)
check(floorPrice(11910000n)===729791n && floorPrice(11910001n)===729792n)
console.log(tests,'synthetic paired timing and sign checks passed')
