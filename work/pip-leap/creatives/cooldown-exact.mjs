// Offline arithmetic on supplied rows only. No user data or I/O.
// Rows are scheduled slots carrying a certified full raw packet or explicit invalidity.
// net is a decimal string in percentage points after the one existing charge.
// Extra decimal places are rejected, never silently rounded.
const BASE = 2520n, UNIT = 1000000000000000000n
const SCALE = BASE * BASE * UNIT
const expect = (ok,why)=>{ if(!ok) throw Error(why) }
function units(t) {
  if(t===null || t===undefined) return null
  expect(typeof t==='string' && /^-?\d+(?:\.\d{1,18})?$/.test(t),'expected net pp as exact decimal')
  const [a,b='']=t.replace('-','').split('.')
  return (t.startsWith('-')?-1n:1n)*(BigInt(a)*UNIT+BigInt(b.padEnd(18,'0')))
}
function validate(rows) {
  const ledger=new Map()
  for(const row of rows) {
    const {slot,raw,leaders}=row
    expect(Number.isSafeInteger(slot)&&!ledger.has(slot),'duplicate or invalid slot')
    if(raw!==true) { ledger.set(slot,null); continue }
    expect(Array.isArray(leaders)&&leaders.length<=9,'bad packet')
    expect(new Set(leaders.map(v=>v.team)).size===leaders.length,'multiple leaders in one team')
    for(const v of leaders) {
      expect([v.team,v.base].every(x=>typeof x==='string'&&x.length>0),'missing raw key')
    }
    ledger.set(slot,leaders.map(v=>({...v, amount:units(v.net)})))
  }
  return ledger
}
function dot(values,weights) {
  let n=0n
  for(let i=0;i<values.length;i++) {
    if(!weights[i]) continue
    if(values[i]===null) return null
    n+=values[i]*weights[i]
  }
  return n
}
const add=(D,x,c=1n)=>D.set(x,(D.get(x)||0n)+c)
function schedules(a,k,observed,step) {
  const D=new Map()
  if(k===0||k===a.length) return new Map([[0n,1n]])
  const visit=(i,left,sum)=>{
    if(!left) {add(D,sum*step-observed);return}
    if(a.length-i<left) return
    visit(i+1,left-1,sum+a[i])
    visit(i+1,left,sum)
  }
  visit(0,k,0n)
  return D
}

function one(ledger,slot,lag=2) {
  expect(Number.isSafeInteger(lag)&&lag>=1,'lag must be positive')
  const now=ledger.get(slot)
  if(!now) return {slot,kind:'invalid current'}
  const anchors=[]
  for(let j=slot-lag;j<slot;j++) {
    const packet=ledger.get(j)
    if(!packet) return {slot,kind:'anchor gap'}
    anchors.push(...packet)
  }
  if(!now.length) return {slot,kind:'empty'}
  const K=now.length
  const keep=now.map(v=>!anchors.some(w=>w.team===v.team && w.base===v.base))
  const k=keep.filter(Boolean).length
  const a=now.map(v=>v.amount)
  const full=a.every(x=>x!==null)
  const step=BASE*BASE/BigInt(K)
  const random=step*BigInt(k)/BigInt(K)
  const all=dot(a,keep.map(()=>step))
  const gated=dot(a,keep.map(yes=>yes?step:0n))
  const matched=dot(a,keep.map(()=>random))
  const lift=dot(a,keep.map(yes=>yes?0n:-step))
  const excess=dot(a,keep.map(yes=>(yes?step:0n)-random))
  const rank=(full||k===0||k===K)?schedules(a,k,gated,step):null
  return {slot,kind:full?'complete':'unpriced',K,k,keep,all,gated,matched,lift,excess,rank}
}
// D stores exact frequencies of (random minus observed) per equal-weight start.
// The joint product law is a specified within-start randomization, not a factual
// assertion that market outcomes or adjacent windows are independent.
function combine(D,H,limit) {
  if(!D||!H) return null
  const out=new Map()
  for(const [x,n] of D) for(const [y,m] of H) {
    add(out,x+y,n*m)
    if(out.size>limit) return null
  }
  return out
}
function tail(D) {
  if(!D) return null
  let higher=0n,ties=0n,total=0n
  for(const [x,n] of D) {
    if(x>0n) higher+=n
    if(x===0n) ties+=n
    total+=n
  }
  return {higher,ties,upper:higher+ties,total}
}
function summarize(records, limit=4096) {
  const active=records.filter(r=>r.kind==='complete')
  if(!active.length) return {slots:[],denominator:0n,tail:null}
  const terms=['all','gated','matched','lift','excess']
  const sums=Object.fromEntries(terms.map(t=>[t,active.reduce((s,r)=>s+r[t],0n)]))
  const D=active.reduce((d,r)=>combine(d,r.rank,limit),new Map([[0n,1n]]))
  return {slots:active.map(r=>r.slot),denominator:SCALE*BigInt(active.length),
    ...sums,tail:tail(D),rankBudgetExceeded:!D}
}
function panel(rows,first,last,lag=2) {
  expect(Number.isSafeInteger(first)&&Number.isSafeInteger(last)&&last>=first,'invalid horizon')
  const ledger=validate(rows)
  const records=[]
  for(let i=first;i<=last;i++) records.push(one(ledger,i,lag))
  const priced=summarize(records)
  return {records,priced,fullSupport:priced.slots.length===records.length}
}

function selfTest() {
  const r=(slot,bases,net=[])=>({slot,raw:true,leaders:[...bases].map((base,i)=>
   ({team:String(i+1),base,quote:'T',net:net[i]??null}))})
  const invalid=slot=>({slot,raw:false})
  const histories=['A','B'].map(first=>[r(7,'ZCH'),r(8,first+'DE'),
    r(9,'ACF',['0','-6.3','0.3']),r(10,'BCG',['0','4.2','0.3'])])
  const base=histories.map(rows=>panel(rows,9,10).priced)
  for(const [i,p] of base.entries()) {
    expect(p.tail.total===9n && p.tail.ties===1n,'two starts')
    expect(p.tail.upper===[5n,2n][i],'conditional tails')
    expect(p.all*4n===-p.denominator && p.gated*10n===p.denominator,'mean')
    expect(p.excess*[15n,60n][i]===[-1n,31n][i]*p.denominator,'residual')
  }
  const extensions=[11,12,13,14].map((slot,i)=>r(slot,'AC'+'IJKL'[i],['12.3','12.3','0.3']))
  const nested=histories.map(rows=>panel([...rows,...extensions],9,14).priced)
  for(const [i,p] of nested.entries()) {
    expect(p.tail.total===729n && p.tail.ties===1n,'extended')
    expect(p.tail.upper===[725n,722n][i],'extended tails')
    expect(p.excess*[5n,180n][i]===p.denominator*[-9n,-289n][i],'extended residual')
  }
  const outage=[invalid(8),r(9,'AB'),r(10,'AC',['-8','0']),r(11,'DB',['0','-0.8']),
    invalid(12),r(13,'EF',['0','0']),r(14,'GH',['0','0'])]
  const coverage=[1,2,3].map(h=>panel(outage,9,14,h).priced.slots.join(','))
  expect(coverage.join('|')==='10,11,14|11|','gap support')
  const short=panel(outage,9,11,1),long=panel(outage,9,11,2)
  expect(short.priced.excess===short.priced.denominator,'native mean')
  expect(short.records[2].excess===0n&&long.records[2].excess*5n===SCALE,'same support')
  const both=[r(7,'AB'),r(8,''),r(9,'AB'),r(10,'CD'),r(11,'CE',['0','0'])]
  both[2].leaders[0].quote='C'
  const cases=panel(both,9,11)
  const [skip,keep,tie]=cases.records
  expect(skip.k===0 && skip.all===null && skip.gated===0n && skip.excess===0n,'skip all')
  expect(keep.k===2 && keep.all===null && keep.gated===null && keep.excess===0n,'keep all')
  expect(tie.k===1 && tail(tie.rank).ties===2n && !cases.fullSupport,'unpriced flags')
  const open=panel([r(7,'AB'),r(8,''),r(9,'AC',[null,'1'])],9,9).records[0]
  expect(open.gated*2n===SCALE && open.excess===null && open.rank===null,'missing skip value')
  const missing=panel([r(7,'AB'),r(8,''),r(9,'AC',['1',null])],9,9).records[0]
  expect(missing.gated===null && missing.lift*2n===-SCALE,'missing keep value')
  const limited=summarize(panel(histories[0],9,10).records,1)
  expect(limited.rankBudgetExceeded && !limited.tail && limited.excess===base[0].excess,'rank budget')
  return {twoStarts:base.map(x=>String(x.tail.upper)+'/9'),
          sixStarts:nested.map(x=>String(x.tail.upper)+'/729'),coverage}
}
// Authorized anonymized summary only. No backfilled roster for an all-skipped start.
function evidenceTest() {
  const record=(K,kept,values)=>{
    const a=values.map(units)
    const k=kept.length, step=BASE*BASE/BigInt(K)
    const all=dot(a,a.map(()=>step)), gated=dot(a,a.map((_,i)=>kept.includes(i)?step:0n))
    const matched=all*BigInt(k)/BigInt(K)
    const rank=schedules(a,k,gated,step)
    return {K,k,all,gated,matched,excess:gated-matched,lift:gated-all,rank,kind:'complete'}
  }
  const skipped=(K,x)=>{
    const all=units(x)*BASE*BASE
    return {K,k:0,all,gated:0n,matched:0n,excess:0n,lift:-all,rank:new Map([[0n,1n]]),kind:'complete'}
  }
  const rows=[
    skipped(4,'-0.453299172980298'), skipped(2,'-0.27198257931899994'),
    record(4,[1,2],['-0.184851149','-0.165141460','-0.329218817','-0.307427341']),
    skipped(3,'-0.6133602062437693'), skipped(2,'-0.5242014076881429'),
    record(3,[0],['-0.158931341','-0.234822052','-0.091344584'])
  ].map((r,i)=>({...r,slot:i+9}))
  const early=summarize(rows.slice(0,2)), full=summarize(rows)
  expect(early.tail.total===1n && early.excess===0n,'prefix tie')
  expect(full.tail.total===18n&&full.tail.higher===9n&&full.tail.ties===1n,'exact rank')
  expect(full.excess>0n&&full.gated<0n&&summarize(rows.slice(0,5)).excess<0n,'sign')
  const pairs=[...rows[2].rank.keys()], single=[...rows[5].rank.keys()]
  const matrix=pairs.map(x=>single.map(y=>x+y))
  const absolute=matrix.flat().filter(x=>x!==0n).map(x=>x<0n?-x:x)
  const closest=absolute.reduce((a,b)=>a<b?a:b)
  expect(closest*1000000000000n===86741125n*full.denominator,'minimum margin')
  const feasible=[]
  function assign(i,remaining,strict,tie) {
    if(i===6) {feasible.push([strict,strict+tie,tie]);return}
    for(let j=0;j<3;j++) if(remaining[j]>0) {
      const x=matrix[i][j]
      remaining[j]--
      assign(i+1,remaining,strict+Number(x>0n),tie+Number(x===0n))
      remaining[j]++
    }
  }
  assign(0,[2,2,2],0,0)
  const coupling=[0,1,2].map(i=>[Math.min(...feasible.map(r=>r[i])),Math.max(...feasible.map(r=>r[i]))])
  expect(feasible.length===90&&String(coupling)==='1,5,2,5,0,1','joint ranges over sixths')
  const decimal=(a,p=full)=>Number(a)/Number(p.denominator)
  return {earlyLift:decimal(early.lift,early),loss:decimal(full.gated),all:decimal(full.all),
    lift:decimal(full.lift),uniformLift:decimal(full.matched-full.all),excess:decimal(full.excess),
    exactTail:full.tail,closest:decimal(closest),coupling}
}
function timeInMarket() {
  const principal=723662n
  const F=6129n
  const buy=price=>principal*1000n/price
  const sell=(quantity,price)=>quantity*price/1000n
  const witness=[125n,80n].map(last=>{
    const steps=[]
    for(let j=0;j<8;++j) {
      const p=j<4?100n:last, qty=buy(p)
      const proceeds=sell(qty,p)
      expect(proceeds===principal,'synthetic flat exit')
      steps.push({open:120*j,close:120*j+17,qty,p,proceeds})
    }
    const repeated=steps.reduce((s,r)=>s+r.proceeds-principal-F,0n)
    const carry=sell(steps[0].qty,last)-principal-F
    return {last,repeated,carry,startQty:steps[0].qty,endQty:steps[7].qty}
  })
  expect(witness[0].carry===174786n&&witness[1].carry===-150862n,'gap reversal')
  expect(witness.every(v=>v.repeated===-49032n),'charge')
  return witness
}
function selfCheck() {
  return {synthetic:selfTest(),summary:evidenceTest(),holding:timeInMarket()}
}

export {panel,summarize,selfCheck}
const verified=selfCheck()
console.log(JSON.stringify(verified,(_,v)=>typeof v==="bigint"?v.toString():v,2))
