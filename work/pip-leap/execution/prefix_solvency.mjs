// Offline synthetic ledger for eight scheduled starts. No provider or file reads.
// K subunits per quote micro, V per lamport. Marks are constant only in this fixture.
const K=100000n, V=6129n, P=723662n, F=50000n, Y=729791n
const U=7667100n, N=10000000n, G=1100000n, D=767350n
const budget=8280000n*K, hard=820000n*K
const first=2*3600+20*60
const minutes=[0,100,240,360,460,600,740,840]
const max=(a,b)=>a>b?a:b
const ceil=(a,b)=>a/b+(a%b>0n?1n:0n)
function requireThat(t,msg){if(!t)throw Error(msg)}
function amount(x){requireThat(typeof x==='bigint'&&x>=0n,'Missing or invalid amount');return x}
function admissible(a,b) {
  return [a,b].every(x=>Number.isInteger(x)&&x>=-60&&x<92)&&Math.abs(b-a)<=120
}
// A synthetic schedule can have delayed, partial or unconfirmed quote credit.
// No receipt is silently substituted for a missing amount. null delay means held.
function schedule(modify=()=>({})) {
  const rows=minutes.map((t,i)=>{
    const s={a:0,b:0,feeIn:F,feeOut:F,deposit:0n,close:0n,returnLag:null,
             payouts:[[Y,84*60]],...modify(i)}
    requireThat(admissible(s.a,s.b),'Invalid timing')
    for(const x of [s.feeIn,s.feeOut,s.deposit,s.close]) amount(x)
    const delay=x=>x===null || Number.isInteger(x)&&x>=0
    requireThat(delay(s.returnLag)&&s.payouts.length>0,'Invalid release')
    for(const [y,d] of s.payouts){amount(y);requireThat(delay(d),'Invalid credit')}
    const buy=first+t*60+s.a, sale=first+(t+17)*60+s.b
    return {...s,buy,sale,id:i+2}
  })
  return rows
}
// analyzeAll=true gives requirements for a stipulated all-eight path, even if unfunded.
// false gives a roll-forward in which a refused opening creates no future cash events.
function trace(rows,{u=U,n=N,analyzeAll=false,postedFirst=false}={}) {
  amount(u);amount(n)
  const initial=K*u+V*n
  requireThat(initial<=budget && n>=G,'Outside fixture endowment')
  const events=[]
  for (const s of rows){
    const push=(kind,t,x=0n)=>events.push({kind,t,s,x})
    push('open',s.buy);push('sale',s.sale)
    for (const [y,lag] of s.payouts) if(lag!==null)push('credit',s.sale+lag,y)
    if(s.returnLag!==null)push('refund',s.sale+s.returnLag,s.deposit)
  }
  const rank=e=>e.kind==='sale'?0:e.kind==='open'?(postedFirst?2:1):(postedFirst?1:2)
  events.sort((a,b)=>a.t-b.t||rank(a)-rank(b)||a.s.id-b.s.id)
  let du=0n,dn=0n,reserved=0n,locked=0n,billed=0n,due=0n,gross=0n
  let needU=0n,needN=G,needTotal=0n,hardPass=true
  const accepted=new Set(),lots=new Set(),history=[],starts=[],shared=new Map()
  for(const {kind,t,s,x} of events) {
    const {id}=s
    if(kind!=='open'&&!accepted.has(id))continue
    const free=n+dn-G-reserved, spend=(u+du)*K+free*V
    let status=kind
    if(kind==='open'){
      if(s.shared) requireThat(s.returnLag===null && s.close===0n &&
        (!shared.has(s.shared)||shared.get(s.shared)===s.deposit),'Ambiguous shared setup')
      const add=s.shared && shared.has(s.shared)?0n:s.deposit
      const firstDebit=P*K+(add+s.feeIn)*V
      const required=add+s.feeIn+s.feeOut+s.close
      const why=[]
      if(firstDebit>hard)why.push('hard cap')
      if(spend<10n*firstDebit)why.push('liquid cap')
      if(u+du<P)why.push('quote')
      if(free<required)why.push('native')
      if(lots.size>=3)why.push('inventory')
      starts.push({id,t,spend,firstDebit,u:u+du,n:n+dn,free,reserved,locked,due,why})
      if(why.length&&!analyzeAll)status='skipped'
      else {
        // Threshold on opening wealth uses immediately preceding liquid balances.
        needTotal=max(needTotal,10n*firstDebit-K*du-V*(dn-G-reserved))
        hardPass=hardPass&&firstDebit<=hard&&lots.size<3
        accepted.add(id);lots.add(id)
        if (s.shared)shared.set(s.shared,s.deposit)
        du-=P;dn-=add+s.feeIn;locked+=add;billed+=s.feeIn
        reserved+=s.feeOut+s.close
      }
    }else if(kind==='sale'){
      requireThat(lots.delete(id),'No matching lot')
      const price=s.payouts.reduce((a,p)=>a+p[0],0n)
      dn-=s.feeOut+s.close;reserved-=s.feeOut+s.close;billed+=s.feeOut+s.close
      due+=price;gross+=price-P
    }else if(kind==='credit'){
      du+=x;due-=x
    }else if(kind==='refund'){
      dn+=x;locked-=x
    }
    needU=max(needU,-du);needN=max(needN,G+reserved-dn)
    requireThat(du+P*BigInt(lots.size)+due===gross,'Quote conservation')
    requireThat(dn+locked+billed===0n,'Native conservation')
    requireThat(due>=0n&&locked>=0n&&reserved>=0n,'Bad obligation state')
    if(!analyzeAll)requireThat(u+du>=0n&&n+dn>=G+reserved,'Unfunded debit')
    history.push({t,id,status,u:u+du,n:n+dn,locked,reserved,due,billed,
      spend:(u+du)*K+(n+dn-G-reserved)*V})
  }
  const floorU=max(needU,ceil(needTotal-V*n,K))
  const floorN=max(needN,ceil(needTotal-K*u,V))
  return {starts,history,needU,needN,needTotal,floorU,floorN,hardPass,
    complete:accepted.size===rows.length && starts.every(s=>!s.why.length),
    skipped:starts.filter(s=>s.why.length).map(s=>s.id),
    cash:du*K+dn*V,claim:locked*V+due*K,finalU:u+du,finalN:n+dn}
}
let tests=0
function test(x){++tests;requireThat(x,'Unit check '+tests)}
const full=(rows,options={})=>trace(rows,{...options,analyzeAll:true})
const constant=(y=Y,lag=5040)=>schedule(()=>({payouts:[[y,lag]]}))
const retained=schedule(()=>({deposit:D})), reused=schedule(()=>({deposit:D,shared:'one'}))
const closed=schedule(()=>({deposit:D,close:F,returnLag:0}))
const base=schedule(), t=trace(base), f=full(base)
test(t.history.length===24 && t.complete && t.cash===0n && t.claim===0n)
test(t.finalU===7716132n && t.finalN===9200000n)
test(t.starts.filter(x=>x.due>0n).map(x=>x.id).join()==='3,6,9')
test(f.needU===1447324n && f.needN===1900000n && f.needTotal===8064475n*K)
test(f.floorU===7451575n && f.floorN===6483521n)
test(trace(base,{u:f.floorU}).complete && trace(base,{u:f.floorU-1n}).skipped[0]===3)
test(trace(base,{n:f.floorN}).complete && trace(base,{n:f.floorN-1n}).skipped[0]===3)
test(trace(base,{u:1447324n,n:111481089n}).complete)
test(trace(base,{u:1447323n,n:111481089n}).skipped[0]===3)
test(trace(base,{u:8163549n,n:1900000n}).complete)
test(trace(base,{u:8163549n,n:1899999n}).skipped[0]===9)
for(let k=11n;k<=1120n;k++){
  test(trace(base,{u:8280000n-V*k,n:100000n*k}).complete===(k>=19n && k<=1114n))
}
test(full(reused).floorU===7498606n && full(reused).needN===2667350n)
test(trace(reused).cash===-D*V && trace(reused).claim===D*V)
test(full(retained).floorU===8251100n && full(retained).needN===8038800n)
test(full(retained).needTotal>budget && trace(retained).skipped.join()==='3,6,9')
test(full(closed).floorU===7943336n && full(closed).needN===3067350n)
test(trace(closed).skipped.join()==='3,6,9')
test(full(schedule(()=>({feeIn:5000n,feeOut:5000n}))).needN===1180000n)
test(!full(schedule(()=>({deposit:1521839n}))).hardPass)
test(full(schedule(()=>({deposit:1521838n}))).hardPass)
test(admissible(60,-60) && admissible(-60,60))
test(!admissible(61,-60) && !admissible(-60,61))
test(!admissible(92,92) && !admissible(-61,-61))
const allEarly=schedule(()=>({b:-60,a:1}))
test(full(allEarly).floorU===6721784n && full(allEarly).needU===P)
test(trace(constant(Y,203*60),{postedFirst:true}).complete)
test(trace(constant(Y,203*60)).skipped[0]===6)
test(trace(constant(Y,203*60+1),{postedFirst:true}).skipped[0]===6)
const worst=delay=>schedule(i=>({a:i===4?-60:0,b:i===2?91:0,payouts:[[Y,delay]]}))
test(trace(worst(12029),{postedFirst:true}).complete)
test(trace(worst(12030),{postedFirst:true}).skipped[0]===6)
test(trace(worst(12029)).skipped[0]===6)
for(let i=0;i<8;i++){
  const oneHeld=schedule(j=>({payouts:[[Y,i===j?null:5040]]}))
  test(trace(oneHeld).skipped[0]===[6,6,6,9,9,9,undefined,undefined][i])
}
const split=(x,extra=0n,levy=false,early=false)=>{
  const pay=v=>levy?v-ceil(v,1000n):v
  return schedule(()=>({feeOut:F+extra,a:early?1:0,b:early?-60:0,
    payouts:[[pay(x),5040],[pay(Y-x),12600]]}))
}
for(const [x,extra,levy,early] of [[514266n,0n,false,false],[257133n,0n,false,true],
    [526524n,F,false,false],[263262n,F,false,true],[528515n,F,true,false],[264258n,F,true,true]]){
  test(trace(split(x,extra,levy,early)).complete)
  test(trace(split(x-1n,extra,levy,early)).skipped[0]===6)
}
test(trace(constant(693871n)).complete && trace(constant(693870n)).skipped[0]===9)
test(full(constant(Y-1n)).floorU===7451581n)
const adverse=[637519n,668164n,668164n,668165n,760604n,760604n,868712n,838068n]
const swap=[...adverse];[swap[2],swap[3]]=[swap[3],swap[2]]
const shift=[...swap];shift[5]++;shift[6]--
const series=a=>schedule(i=>({payouts:[[a[i],5040]]}))
test(trace(series(adverse)).skipped.join()==='6,9')
test(trace(series(swap)).skipped.join()==='9')
test(trace(series(shift)).complete)
for(const v of [adverse,swap,shift])test(full(series(v)).cash===31672n*K)
for(const m of [146519n,146520n])test(trace(schedule(()=>({feeIn:F+m,feeOut:F+m}))).complete===(m===146519n))
// Each of three possible adjacent overlaps can occur independently.
for(let mask=0;mask<8;mask++){
  const start=[1,4,7].filter((_,j)=>(mask&(1<<j))!==0)
  const local=schedule(i=>({a:start.includes(i)?61:0}))
  const occupied=full(local)
  test(occupied.starts.filter(x=>x.due).length===3-start.length)
  test(occupied.floorU===(mask===7?6721784n:7451575n))
}
// Verify the all-prefix threshold against simulated decisions over assorted endowments.
for(const plan of [base,reused,retained,closed,allEarly,constant(693870n),
                   series(adverse),series(swap),series(shift),split(514266n)]){
  const w=full(plan)
  for(const n of [1800000n,1900000n,10000000n,50000000n,111481089n]){
    const lo=max(w.needU,ceil(w.needTotal-V*n,K))
    const hi=(budget-V*n)/K
    for(const u of [lo-1n,lo,hi]){
      if(u<0n || u>hi)continue
      const solvent=w.hardPass && u>=w.needU && n>=w.needN && u*K+n*V>=w.needTotal
      test(trace(plan,{u,n}).complete===solvent)
    }
  }
}
function ledgerCsv(q) {
  const lines=['utc_2026_12_27,start_id,event,usdc_micros,native_lamports,held_lamports,reserved_lamports,receivable_micros,fees_paid_lamports,spendable_1e5_per_micro']
  const two=x=>String(x).padStart(2,'0')
  for(const z of q.history){
    const time=two(Math.floor(z.t/3600))+':'+two(Math.floor(z.t/60)%60)+':'+two(z.t%60)
    lines.push([time,z.id,z.status,z.u,z.n,z.locked,z.reserved,z.due,z.billed,z.spend].join(','))
  }
  return lines.join('\n')
}
console.log(tests,'synthetic solvency tests passed')
console.log(ledgerCsv(t))
