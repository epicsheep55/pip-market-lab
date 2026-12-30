// Compare nominal synthetic settlement conventions. No observed orders or balances.
const P=723662n,V=6129n,K=100000n,G=1100000n,fee=50000n
const times=[0,100,240,360,460,600,740,840].map(m=>m*60)
const mixes=[[7667100n,10000000n],[729072n,123200000n]]
function simulate([u,n],y,fromBuy,shifts=times.map(()=>0)){
  if(u*K+V*n!==8280000n*K)throw Error('Unequal starting endowments')
  let pending=[],ids=[]
  for(const [i,t] of times.entries()){
    const start=t+shifts[i],sale=t+1020
    if(shifts[i]<-60 || shifts[i]>=92 || sale-start<900 || sale-start>1140)throw Error('Clock')
    u+=BigInt(pending.filter(c=>c<start).length)*y
    pending=pending.filter(c=>c>=start)
    const spendable=u*K+V*(n-G),opening=P*K+V*fee
    if(u<P || n<G+2n*fee || opening>820000n*K || 10n*opening>spendable)continue
    u-=P;n-=2n*fee
    pending.push(fromBuy?start+121*60:sale+84*60)
    ids.push(i+2)
  }
  return ids.join(',')
}
for(const [i,m] of mixes.entries())for(const y of [P,729791n])for(const fromBuy of [true,false]){
  const ids=simulate(m,y,fromBuy)
  const expected=i===0?'2,3,4,5,6,7,8,9':fromBuy?'2,4,6,7,8':'2,4,5,7,8'
  if(ids!==expected)throw Error('Nominal comparison')
  console.log('U',m[0].toString(),'Y',y.toString(),fromBuy?'buy+121m':'sale+84m',ids)
}
// Witness offsets. The 100-minute adjacent pairs do not share members.
for(let mask=0;mask<16;mask++){
  const offsets=times.map(()=>0)
  ;[1,3,4,7].forEach((i,k)=>{if(mask&(1<<k))offsets[i]=61})
  const a=simulate(mixes[1],P,true,offsets)
  const b=simulate(mixes[1],P,false,offsets)
  if(a.split(',').length!==5 || b.split(',').length!==5+offsets.filter((s,i)=>s&&i!==3).length)
    throw Error('Jitter witness')
}
