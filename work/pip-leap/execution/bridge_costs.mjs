// Synthetic only. K units per quote micro and V per lamport.
const K=100000n,V=6129n,P=723662n,F=50000n,D=767350n,B=754475n
const ceil=x=>(x+K-1n)/K
const win=x=>x/K+1n
function choice({bridge=false,pre=0n,post=0n,released=0n}={}) {
  const deposit=D+(bridge?B:0n)
  if ([pre,post,released].some(x=>typeof x!=='bigint'||x<0n)||released>deposit)
    throw Error('Invalid fee or release')
  const first=deposit+F+pre
  const required=first+F+post
  const open=P*K+first*V
  const cost=P*K+(required-released)*V
  return {open,required,cost,cap:open<=820000n*K,flat:ceil(cost),positive:win(cost)}
}
let count=0
function test(v){count++;if(!v)throw Error('Failed check '+count)}
const direct=choice(),via=choice({bridge:true})
const early=choice({bridge:true,pre:F}),late=choice({bridge:true,post:F})
const returned=choice({bridge:true,post:F,released:B})
test(direct.required===867350n && via.required===1621825n)
test(direct.open===77375738150n && via.open===81999915425n)
test(direct.flat===776822n && via.flat===823064n)
test(via.cap && !early.cap && late.cap)
test(early.open===82306365425n && early.required===1671825n)
test(early.cost===late.cost && late.flat===826129n)
test(win(via.cost-direct.cost)===46242n)
test(win(late.cost-direct.cost)===49307n)
test(win(returned.cost-direct.cost)===3065n)
test(choice({bridge:true,pre:13n}).cap && !choice({bridge:true,pre:14n}).cap)
test(choice({bridge:true,released:B/2n}).flat===799943n)
test(choice({bridge:true,released:D+B}).positive===729792n)
test(670000n*K-direct.cost<720000n*K-via.cost && 720000n*K<via.cost)
test((820000n*K-(P*K+(D+F+F)*V))/V===704488n)
test(8n*5780n*K<B*V && 8n*5781n*K>B*V)
test(ceil((B+7n*F)*V)===67694n && ceil(8n*F*V)===24516n)
for(const released of [0n,1n,B/2n,B,D+B])for(const post of [0n,F,F+F]){
  const r=choice({bridge:true,post,released})
  test((r.flat-1n)*K<r.cost && r.flat*K>=r.cost)
  test((r.positive-1n)*K<=r.cost && r.positive*K>r.cost)
}
// A displayed rate can conceal a change in the sign of a premium.
test(46242n*K>B*V && 46242n*K*100n<B*612905n)
test(P*K*100n+(D+B+F)*612905n<=820000n*K*100n)
// Two integer floors, with source lot 10 and intermediate lot 100.
const after=x=>x*499n/500n
let partial=null,full=null
for(let i=0n;i<=830000n;i+=10n){
  const h=after(i),sold=h-h%100n
  if(after(sold)<via.flat)continue
  partial??=i
  if(h===sold) {full=i;break}
}
test(partial===826460n && full===829560n)
// Hypothetical fee-free constant-product pools. Each sale restarts the original state.
const swap=(x,y,i)=>y*i/(x+i)
const dx=18070800n,w=9289000000n,z=569322810n
const two=i=>swap(w,z,swap(z,w,i))
test(swap(dx,dx,swap(dx,dx,P))===670000n)
test(two(P)===721826n && two(two(P))===720000n)
test(50000n*K-B*V===375822725n)
console.log(count,'synthetic bridge comparisons passed')
