// Pure arithmetic witness. All events and balances are synthetic.
// Only the seven supplied calendar gaps are used. No files or network.
const gaps=[83,123,103,83,123,123,83]
const opens=[0]
for(const gap of gaps) opens.push(opens.at(-1)+17+gap)
const principal=723662, fee=50000, deposit=1521825
const check=(ok,msg)=>{if(!ok) throw Error(msg)}
const addAll=xs=>xs.reduce((a,b)=>a+b,0)

function schedule({anchor='open', lag=121, observed={}, failures=[], unresolved=[],
                   overrides={}, extra=[]}={}) {
  check(['open','close'].includes(anchor)&&lag>=0,'clock')
  const events=[{minute:-2,type:'retain',id:'stable account'},
                {minute:-1,type:'retain',id:'asset account'}]
  for(let j=0;j<opens.length;j++) {
    const slot=j+1, minute=opens[j], close=minute+17
    const earliest=minute+(anchor==='close'?17:0)+lag
    check(earliest>=close,'cannot settle before sale')
    events.push({minute,type:'offer',slot})
    if(unresolved.includes(slot)) events.push({minute:close,type:'unknown',slot})
    else if(failures.includes(slot)) events.push({minute:close,type:'paidFailure',slot})
    else {
      events.push({minute:close,type:'sell',slot,amount:overrides[slot]??principal})
      events.push({minute:Math.max(earliest,observed[slot]??earliest),type:'credit',
                   slot,id:'receipt-'+slot,amount:overrides[slot]??principal,earliest})
    }
  }
  events.push(...extra)
  // A verified credit before the decision at a tied minute has priority.
  // To test strict-before semantics use a later observed time.
  for(const e of events) {
    check(Number.isFinite(e.minute),'unverified receipt time')
    if(e.amount!==undefined) check(Number.isSafeInteger(e.amount)&&e.amount>=0,'amount')
  }
  return events.sort((a,b)=>a.minute-b.minute || Number(a.type==='offer')-Number(b.type==='offer'))
}

function replay(events,{until=Infinity,stable=820000,native=3843650,allowed=null}={}) {
  let free=stable, external=0, suspense=0, locked=0, nativeFree=native, reserved=0,
      paid=0, saleDelta=0, exitCharges=0
  let previous=-Infinity
  const slots=new Map(), retained=new Set(), seen=new Map(), unclassified=new Map(), history=[]
  const accepted=[],missed=[]
  function snapshot() {
    const states=[...slots.values()]
    const held=addAll(states.filter(t=>t.state==='holding'||t.state==='unresolved'||t.state==='failed').map(()=>principal))
    const pending=addAll(states.filter(t=>t.state==='pending').map(t=>t.amount))
    check(free+held+pending===stable+saleDelta+external,'stable reconciliation')
    check(nativeFree+reserved+paid+locked===native,'native reconciliation')
    check(free>=0&&nativeFree>=0&&reserved>=0,'insufficient funds')
    return {free,held,pending,external,suspense,saleDelta,nativeFree,locked,reserved,paid}
  }
  for(const e of events) {
    if(e.minute>until) break
    check(e.minute>=previous,'out-of-order event')
    previous=e.minute
    const lot=slots.get(e.slot)
    let result=e.type
    if(e.type==='retain') {
      check(!retained.has(e.id),'duplicate account')
      retained.add(e.id); nativeFree-=deposit; locked+=deposit
    } else if(e.type==='offer') {
      check(!lot,'duplicate offer')
      if(allowed&&!allowed.includes(e.slot)) result='excluded in test'
      else if(free<principal||nativeFree<2*fee) {missed.push(e.slot); result='unfunded'}
      else {
        slots.set(e.slot,{state:'holding'})
        accepted.push(e.slot)
        free-=principal; nativeFree-=2*fee; reserved+=fee; paid+=fee
      }
    } else if(e.type==='unknown'||e.type==='paidFailure'||e.type==='sell') {
      if(!lot) continue
      check(lot.state==='holding','sale without open lot')
      if(e.type==='unknown') lot.state='unresolved'
      else {
        reserved-=fee; paid+=fee; exitCharges++
        if(e.type==='paidFailure') lot.state='failed'
        else {
          lot.state='pending'; lot.amount=e.amount
          saleDelta+=e.amount-principal
        }
      }
    } else if(e.type==='credit'||e.type==='external'||e.type==='ambiguous') {
      if(e.type==='credit'&&!lot) continue
      const signature=[e.type,e.slot,e.amount].join('/')
      check(e.id,'missing synthetic event id')
      if(seen.has(e.id)) {
        check(seen.get(e.id)===signature,'conflicting transfer')
        result='duplicate ignored'
      } else {
        seen.set(e.id,signature)
        if(e.type==='ambiguous') {suspense+=e.amount; unclassified.set(e.id,e.amount)}
        if(e.resolves) {
          check(e.type!=='ambiguous'&&unclassified.get(e.resolves)===e.amount,'unlinked resolution')
          suspense-=e.amount; unclassified.delete(e.resolves)
        }
        if(e.type==='external') {free+=e.amount; external+=e.amount}
        if(e.type==='credit') {
          check(lot.state==='pending'&&lot.amount===e.amount&&e.minute>=e.earliest,'bad claim')
          lot.state='paid'; free+=e.amount
        }
      }
    } else throw Error('unknown event')
    history.push({minute:e.minute,slot:e.slot??null,result,...snapshot()})
  }
  return {accepted,missed,exitCharges,history,...snapshot()}
}

function verify() {
  const run=(params={},until=857,initial={})=>replay(schedule(params),{until,...initial})
  const same=(a,b)=>String(a)===String(b)
  check(same(opens,[0,100,240,360,460,600,740,840]),'actual clock')
  const flat=run()
  check(same(flat.accepted,[1,3,5,6,7])&&same(flat.missed,[2,4,8]),'baseline schedule')
  check(flat.free===96338&&flat.pending===723662&&flat.held===0,'stable at 857')
  check(flat.nativeFree===300000&&flat.paid===500000&&flat.reserved===0,'native at 857')
  check(run({},861).free===820000,'opening based release')
  check(run({anchor:'close'},861).free===96338&&run({anchor:'close'},878).free===820000,'sale based release')
  const high=run({},857,{stable:2*principal})
  check(high.accepted.length===8&&high.pending===2*principal&&high.free===0&&high.nativeFree===0,'full')
  check(run({},857,{stable:2*principal-1}).accepted.length===5,'one micro short')
  check(run({},857,{stable:2*principal,native:3843649}).accepted.length===7,'one lamport short')
  check(same(run({lag:120}).accepted,[1,3,4,6,7]),'ordered same-minute cutoff')
  const stale=run({observed:{1:241}})
  check(same(stale.accepted,[1,4,6,7]),'receipt seen too late')
  const duplicate={type:'credit',id:'receipt-1',amount:principal,earliest:121,slot:1,minute:122}
  check(same(run({extra:[duplicate]}).accepted,flat.accepted),'double principal')
  let rejected=false
  try { run({extra:[{...duplicate,amount:principal-1}]}) }
  catch(e) { rejected=e.message==='conflicting transfer' }
  check(rejected,'conflicting receipts not quarantined')
  const unknown=run({unresolved:[1]})
  check(unknown.free===96338&&unknown.held===principal&&unknown.reserved===fee&&unknown.paid===fee,'unresolved')
  const failed=run({failures:[7]})
  check(failed.held===principal&&failed.paid===500000&&failed.pending===0,'paid exit failure')
  const cashIn={type:'external',id:'outside',amount:principal,minute:121}
  const outside=run({failures:[1],extra:[cashIn]},121)
  const normal=run({},121)
  check(outside.free===normal.free&&outside.external===principal&&outside.held===principal,'same balance')
  const pending={type:'ambiguous',amount:principal,id:'notice',minute:121}
  const window=schedule({observed:{1:241},extra:[pending]})
  window.find(e=>e.type==='credit'&&e.slot===1).resolves='notice'
  const first=replay(window,{until:240}), resolved=replay(window,{until:241})
  check(first.suspense===principal&&first.free===96338&&resolved.suspense===0&&resolved.free===820000,'claim resolution')
  function masks(params={},native=3843650) {
    const support=Array(9).fill(0)
    for(let m=0;m<256;m++) {
      const allowed=opens.map((_,j)=>j+1).filter(j=>m&(1<<(j-1)))
      const state=run(params,857,{allowed,native})
      if(!state.missed.length) ++support[allowed.length]
    }
    return support
  }
  const eligible=masks(), delayed=masks({observed:{5:601}})
  check(same(eligible,[1,8,24,33,20,4,0,0,0]),'feasible calendar masks')
  check(same(delayed,[1,8,23,28,12,0,0,0,0]),'delayed masks')
  return {opens,accepted:flat.accepted,blocked:flat.missed,eligible,delayed,
    stableAt857:{free:flat.free,pending:flat.pending},nativeAt857:{free:flat.nativeFree,locked:flat.locked,paid:flat.paid}}
}
export {schedule,replay,verify}
console.log(JSON.stringify(verify(), null, 2))

