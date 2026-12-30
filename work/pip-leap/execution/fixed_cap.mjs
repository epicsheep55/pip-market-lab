// Independent synthetic arithmetic for the fixed-cap diagnostic only.
// Starting account states are assumptions. No wallet, reserve or equity test.
const P=723662n, LOW=420000n, CAP=820000n
const locks=[0n,767350n,1521825n]
const floor=(x,d)=>x/d-(x%d<0n?1n:0n), ceil=(x,d)=>-floor(-x,d)
const mark=x=>Array.isArray(x)&&x.length===2&&x.every(v=>typeof v==='bigint'&&v>0n)
function opening(D,S){
  if(!locks.includes(D)||!mark(S))return null
  const [s,t]=S,k=D+50000n,n=k*s,d=1000n*t
  const max=CAP-ceil(n,d),p=max>P?P:max
  return {max,delta:max-P,original:max>=P,selected:p<LOW?null:p,
    lastFull:[96338000n,k],lastAny:[400000000n,k],n,d}
}
// First require a fresh, same-path integer sale of the acquired lot.
// Matching a principal alone does not prove a quote.
function cash(D,S,X,p,y){
  const a=opening(D,S)
  if(!a||a.selected===null||a.selected!==p||!mark(X)||typeof y!=='bigint'||y<0n)return null
  const [x,z]=X
  const d=a.d*z,cost=(p*a.d+a.n)*z+50n*x*a.d
  return {numerator:y*d-cost,denominator:d,nonloss:ceil(cost,d),positive:floor(cost,d)+1n}
}
let tests=0
function check(v){if(!v)throw Error('Failed check '+(tests+1));++tests}
const base=[6129n,100n],higher=[6130n,100n]
for(const D of locks){
  const k=D+50000n
  check(opening(D,[96338000n,k]).selected===P)
  check(opening(D,[96338001n,k]).selected===P-1n)
  check(opening(D,[400000000n,k]).selected===LOW)
  check(opening(D,[400000001n,k]).selected===null)
  check(cash(D,[400000001n,k],base,null,0n)===null)
  for(const p of [LOW,LOW+1n,500000n,650000n,P-1n,P]){
    const n=(CAP-p)*1000n
    for(const step of [-999n,0n,1n]){
      const S=[n+step,k],r=opening(D,S)
      const m=step===1n?p-1n:p
      check(r.max===m && r.selected===(m<LOW?null:m))
      check(1000n*k*(CAP-m)>=k*(n+step))
      check(1000n*k*(CAP-m-1n)<k*(n+step))
      if(r.selected===null)continue
      for(const X of [base,higher,[1n,7n]]){
        const z=cash(D,S,X,m,0n)
        const value=y=>cash(D,S,X,m,y).numerator
        check(value(z.nonloss)>=0n && value(z.nonloss-1n)<0n)
        check(value(z.positive)>0n && value(z.positive-1n)<=0n)
        check(cash(D,S,X,m+1n,1n)===null)
      }
    }
  }
}
for(const i of [0,1,2]){
  const d=locks[i],r=opening(d,base),v=cash(d,base,base,P,0n)
  check(r.max===[816935n,769904n,723662n][i] && r.selected===P)
  check(v.nonloss===[729791n,776822n,823064n][i])
  check(v.positive===[729792n,776822n,823064n][i])
  check(opening(d,null)===null && opening(d,[0n,1n])===null)
  check(cash(d,base,null,P,1000000n)===null)
}
const high=locks[2]
check(opening(high,higher).selected===723647n)
check(cash(high,higher,base,P,823064n)===null)
check(cash(high,higher,base,P-15n,823064n).numerator<0n)
check(cash(high,base,base,P,823064n).numerator>0n)
check(cash(high,higher,higher,P-15n,823049n).numerator*10000n===-158725n*10000000n)
for (const [s,p,y] of [[612905n,P,823065n],[612906n,P-1n,823064n],[612910n,P-1n,823065n]]){
  const S=[s,10000n]
  check(opening(high,S).selected===p)
  check(cash(high,S,base,p,823064n).nonloss===y)
}
const exact=[96338000n,1571825n]
check(cash(high,exact,base,P,823064n).nonloss===823065n)
check(cash(high,exact,higher,P,823065n).numerator===0n)
check(cash(high,exact,higher,P,823065n).positive===823066n)
console.log(tests,'synthetic fixed-cap checks passed')
