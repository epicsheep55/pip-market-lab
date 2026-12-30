// Closed aggregates only. Counts represent possible redundant visits, never measured requests.
function assert(x,why){if(!x)throw Error(why)}
function plan(n,e,k){
 const r=n-e
 assert(Number.isSafeInteger(n)&&n>0&&r>=1&&r<=n&&Number.isSafeInteger(e)&&Number.isSafeInteger(k)&&k>=1,'domain')
 const lo=Math.max(0,Math.ceil((e-r*(k-1))/k))
 const hi=Math.floor(e/k)
 function witness(blocks){
   const a=Array(r).fill(1)
   a[0]+=k*blocks
   let rest=e-k*blocks
   for(let i=0;i<a.length;i++){
     const extra=Math.min(k-1,rest)
     a[i]+=extra
     rest-=extra
   }
   assert(!rest&&a.reduce((s,t)=>s+t,0)===n,'conservation')
   const checked=a.reduce((s,t)=>s+Math.ceil(t/k),0)
   assert(checked===r+blocks,'block decomposition')
   return {run_length_counts:a.reduce((freq,t)=>{freq[t]=(freq[t]||0)+1;return freq},{}),checked,omitted:n-checked}
 }
 return {k,minimum:witness(hi),maximum:witness(lo)}
}
function allSmall(n,e,k){
 const r=n-e
 let l=Infinity,h=-Infinity
 function f(v,t,c){
  if(t===1){
   let skipped=n-c-Math.ceil(v/k)
   l=Math.min(l,skipped)
   h=Math.max(h,skipped)
   return
  }
  for(let x=1;x<=v-t+1;x++)f(v-x,t-1,c+Math.ceil(x/k))
 }
 f(n,r,0)
 const b=plan(n,e,k)
 assert(l===b.minimum.omitted&&h===b.maximum.omitted,'failed enumeration')
}
let tests=0
for(let n=1;n<=13;n++)for(let e=0;e<n;e++)for(let k=1;k<=14;k++){allSmall(n,e,k); tests++}
const n=516,e=322,r=n-e
const report={n,e,r,minimum_scheduled_span:n+r-1,
 tight_longest_run:[Math.ceil(n/r),e+1],checks:tests,
 cadence_with_gap_reset:[1,2,3,4,5,10,323].map(k=>plan(n,e,k))}
function timeBased(groups){
 let count=0,adjacent=0,checked=0,t=0,last=-50,prev=-50
 for(const [howmany,len,spacing] of groups)for(let run=0;run<howmany;run++){
  for(let i=0;i<len;i++){
   if(i)t+=spacing
   count++;if(t-prev===1)adjacent++
   if(t-last>2){checked++;last=t}
   prev=t
  }
  t+=3
 }
 assert(count===n&&adjacent===e&&prev<1534,'gap-persistent witness')
 return {groups,span:prev+1,checked,omitted:count-checked}
}
const persistentMin=timeBased([[161,3,1],[16,2,2],[1,1,1]])
const persistentMax=timeBased([[1,323,1],[193,1,1]])
assert(persistentMin.checked===Math.ceil((n-Math.floor(e/2))/2),'lower endpoint')
assert(persistentMax.checked===plan(n,e,3).minimum.checked,'upper endpoint')
report.two_cycle_timeout_carry_across_gaps={minimum_checks:persistentMin,maximum_checks:persistentMax}
console.log(JSON.stringify(report,null,2))
