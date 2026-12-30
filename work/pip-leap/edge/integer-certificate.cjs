"use strict"
// Synthetic fixed-state model only. Each directed leg is [X,Y,a,b,mode].
// The retained fraction is a/b. netFloor floors retained input, feeFloor floors the fee.
// A nonpositive bound covers subsets. Any witness needs separate support and funding checks.
const ceilDiv=(n,d)=>(n+d-1n)/d
function output([X,Y,a,b,mode], z) {
  const n=a*z
  if(mode==="fraction") return Y*n/(b*X+n)
  const u=mode==="netFloor"?n/b:ceilDiv(n,b)
  return Y*u/(X+u)
}
function inverse([X,Y,a,b,mode], t) {
  if(t===0n) return 0n
  if(t>=Y) return null
  if(mode==="fraction") return ceilDiv(b*X*t,a*(Y-t))
  const u=ceilDiv(X*t,Y-t)
  return mode==="netFloor"?ceilDiv(b*u,a):b*(u-1n)/a+1n
}
function first(route,t) {
  for(let j=route.length-1;j>=0&&t!==null;j--) t=inverse(route[j],t)
  return t
}
const run=(legs,z)=>legs.reduce((x,leg)=>output(leg,x),z)
// The jump method certifies absence or returns the first strict witness.
// Plateau mode also recovers the exact maximum, retaining the first tie.
// Only for fully specified independent monotone legs and fixed rational cost.
function certify(legs,lo,hi,[num,den],method="jump") {
  if(!legs.length||![lo,hi,num,den].every(n=>typeof n==="bigint")||num<0n||den<=0n||lo<=0n||
     !["jump","plateau"].includes(method)) throw Error("Invalid domain")
  for(const [X,Y,a,b,mode] of legs) if(![X,Y,a,b].every(z=>typeof z==="bigint"&&z>0n)||
     a>b||!["fraction","netFloor","feeFloor"].includes(mode)) throw Error("Invalid leg")
  if(hi<lo) return {result:"empty",steps:0}
  let width=hi-lo, split=legs.length
  for(let j=1;j<=legs.length;j++) {
    const prefix=legs.slice(0,j), n=run(prefix,hi)-run(prefix,lo)
    if(n<width){width=n;split=j}
  }
  const prefix=legs.slice(0,split),K=num/den+1n
  let winner=null,peak=null,steps=0
  for(let m=lo;m<=hi;) {
    const paid=run(legs,m),gap=paid-m
    steps++
    if(method==="plateau"&&(!peak||peak.gap<gap)) peak={m,paid,gap}
    if(gap>=K&&!winner) winner={m,paid,gap}
    if(winner&&method==="jump") break
    const next=method==="jump"?first(legs,m+K):first(prefix,run(prefix,m)+1n)
    const end=next===null||next>hi?hi:next-1n
    if(end<m) throw Error("Nonadvancing interval")
    const h=run(legs,end)
    if(method==="jump"?h>=m+K:h!==paid) throw Error("Unverified interval")
    m=end+1n
  }
  return {result:winner?"strict model witness":"no strict win",steps,winner,peak}
}
function audit(){
const check=(b,msg)=>{if(!b)throw Error(msg)}
const lo=420000n,hi=723662n
// Brute force independently applies the fee as a subtraction or exact ratio.
function oracle(legs,l,h,[num,den]) {
  let first=null,peak=null,count=0
  for(let m=l;m<=h;m++){
    let z=m
    for(const [x,y,a,b,mode] of legs){
      if(mode==="fraction") z=z*a*y/(b*x+a*z)
      else{
        const loss=z*(b-a), u=z-(mode==="feeFloor"?loss/b:(loss+b-1n)/b)
        z=y*u/(x+u)
      }
    }
    const gap=z-m
    if(!peak||gap>peak.gap)peak={m,gap}
    if(den*gap>num){if(!first)first=m;count++}
  }
  return {first,peak,count}
}
function compare(legs,l,h,c) {
  const ref=oracle(legs,l,h,c)
  const j=certify(legs,l,h,c),p=certify(legs,l,h,c,"plateau")
  check((j.winner?.m??null)===ref.first&&(p.winner?.m??null)===ref.first,"earliest")
  check(p.peak.m===ref.peak.m&&p.peak.gap===ref.peak.gap,"maximum")
  return {...ref,jumps:j.steps,plateaus:p.steps}
}
const leg=(x,y,mode)=>[x,y,499n,500n,mode]
const cases=[]
for(const mode of ["fraction","netFloor","feeFloor"]){
 const legs=[leg(998000000n,100000n,mode),leg(99800n,1009770000n,mode)]
 cases.push(compare(legs,lo,hi,[mode==="feeFloor"?7000n:6000n,1n]))
}
check(cases[0].count===0&&cases[0].peak.gap===5992n&&cases[1].peak.gap===-2658n&&cases[2].peak.gap===7447n,"counterexamples")
const t=613000n,u=611774n
const spike=[leg(200n*u,201n*t,"netFloor"),leg(201n*u,202n*619130n,"netFloor")]
const single=compare(spike,lo,hi,[6129n,1n])
check(single.count===1&&single.first===t,"unique")
const modes=["fraction","netFloor","feeFloor"]
let tiny=0
for(const m of modes)for(const n of modes)for(let x=1n;x<=8n;x++)for(let y=1n;y<=8n;y++){
 const legs=[[x,y,1n,3n,m],[y,27n,3n,4n,n]]
 for(const c of [[0n,1n],[7n,2n]]){compare(legs,1n,30n,c);tiny++}
}
return {cases,single,tiny}
}
module.exports={certify,audit}
