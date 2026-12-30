// Synthetic scheduling audit. No network access, execution or approval code.
function auditSchedule(){
  const check=(p,s)=>{if(!p)throw Error(s)}
  const free='possible', blocked='unsupported', missing='unknown'
  function select(states,k){
    const frame=states.map((s,i)=>({s,i}))
    const publicView=frame.map(x=>x.i)
    const eligible=frame.filter(x=>x.s===free).map(x=>x.i)
    const first=eligible.slice(0,k)
    const anchors=frame.slice(0,k).filter(x=>x.s===free).map(x=>x.i)
    const reserve=eligible.filter(i=>i>=k)
    return {publicView,first,anchors,reserve}
  }
  function oracle(states,k){
    const feasible=[]
    for(let i=0;i<states.length;i++)if(states[i]===free && feasible.length<k)feasible.push(i)
    return feasible
  }
  function compare(states,k){
    const {publicView,first,anchors,reserve}=select(states,k)
    const head=states.slice(0,k)
    const U=head.filter(s=>s===blocked).length
    const X=head.filter(s=>s===missing).length
    const capable=head.length-U-X
    // One illustrative quota for known structural gaps. No live scheduler is called.
    const oldExtra=Math.min(U,reserve.length,Math.floor(k/3))
    const fullKnown=Math.min(U,reserve.length)
    const fillAll=Math.min(U+X,reserve.length)
    const oldPossible=capable+oldExtra
    check(first.length===capable+fillAll,'capacity decomposition')
    check(first.join(',')===oracle(states,k).join(','),'ranking')
    check(first.every(i=>states[i]===free),'only possible candidates')
    check(publicView.length===states.length,'public coverage')
    check(anchors.every((a,i)=>first[i]===a),'eligible anchor preservation')
    check(first.length>=oldPossible,'weak capacity dominance')
    check(first.length<=k,'ceiling')
    return {capacity:k,raw:states.length,headBlocked:U,headUnresolved:X,
      headPossible:capable,reserve:reserve.length,quotaKnown:oldPossible,
      refillKnown:capable+fullKnown,refillKnownAndDeferred:first.length,
      selectedIndices:first,vacant:k-first.length}
  }
  function classify(frame,cut,version) {
    // All identifiers are synthetic. Missing evidence stays unresolved.
    const pools=new Map(),incomplete=[]
    const safe=x=>typeof x==='string'&&x.length>0&&x.trim()===x
    for(let i=0;i<frame.length;i++){
      const f=frame[i]
      check(Number.isFinite(f.arrived)&&f.arrived<=cut,'source page outside cutoff')
      if(!Number.isFinite(f.seen)||f.seen>cut||!safe(f.network)||!safe(f.pair)){
        incomplete.push(i);continue
      }
      const k=JSON.stringify([f.network,f.pair])
      if(!pools.has(k))pools.set(k,[])
      pools.get(k).push({f,i})
    }
    const unique=[]
    for(const rows of pools.values()){
      const valid=rows.every(({f})=>[f.base,f.quote,f.program].every(safe)&&
        f.base!==f.quote&&f.network==='test'&&f.attested===true&&
        f.version===version&&Number.isFinite(f.expires)&&cut<f.expires)
      const identities=new Set(rows.map(({f})=>JSON.stringify([f.network,f.program,f.pair,f.base,f.quote])))
      const x=rows[0].f
      let state=missing
      if(valid&&identities.size===1){
        if(x.program==='recognizedProofSource')state=free
        if(x.program==='verifiedOther')state=blocked
      }
      unique.push({first:rows[0].i,rows:rows.length,state})
    }
    check(unique.reduce((s,v)=>s+v.rows,0)+incomplete.length===frame.length,'census')
    return {unique,incomplete}
  }
  const x={network:'test',pair:'p',base:'a',quote:'b',program:'verifiedOther',symbol:'PART',
    arrived:1,seen:2,attested:true,version:1,expires:5}
  const y={...x,base:'c',pair:'q',program:'recognizedProofSource'}
  const z={...x,pair:'r',program:'recognizedProofSource'}
  const rows=[x,{...x},y,z]
  let a=classify(rows,3,1)
  check(a.unique.length===3&&a.unique.map(x=>x.state).join()===[blocked,free,free].join(),'ticker reuse')
  check(a.unique[0].rows===2,'same cutoff duplicate')
  check(classify([x,{...x,base:'new'}],3,1).unique[0].state===missing,'changed base')
  check(classify([x,{...x,program:y.program}],3,1).unique[0].state===missing,'changed venue')
  check(classify([x,{...x,symbol:'ALIAS'}],3,1).unique.length===1,'symbol alias')
  check(classify([x],3,2).unique[0].state===missing,'registry changed')
  check(classify([x],5,1).unique[0].state===missing,'expired')
  check(classify([{...x,seen:4}],3,1).incomplete.length===1,'late verification')
  check(classify([{...x,base:x.quote}],3,1).unique[0].state===missing,'same mints')
  check(classify([{...x,attested:false}],3,1).unique[0].state===missing,'no provenance')
  check(classify([{...x,program:'unlisted'}],3,1).unique[0].state===missing,'no mapping')
  const blind=classify(rows.map((r,i)=>({...r,subsequentOutcome:i%2===0})),3,1)
  check(JSON.stringify(blind)===JSON.stringify(a),'no outcome leakage')
  let rejected=false
  try {classify([{...y,arrived:4}],3,1)} catch {rejected=true}
  check(rejected,'time leak')
  // Hypotheses only. No reference application behavior inferred.
  function preserve(states,k,basis) {
    let checked=[], skipped=[], choices=[], replacements=[]
    const supply=states.map((s,i)=>({s,i})).filter(x=>x.i>=k&&x.s===free)
    let used=0
    let gaps=0
    for(let i=0;i<k;i++){
      const kind=states[i]
      if(kind===blocked){gaps++;skipped.push(i)}
      else checked.push(i)
      const allowance=Math.floor((basis==='gaps'?gaps:i+1)/3)
      if(kind===blocked && used<allowance && used<supply.length){
        const candidate=supply[used++].i
        choices.push(candidate);replacements.push(candidate);checked.push(candidate)
      } else choices.push(i)
      check(used*3<=(basis==='gaps'?gaps:i+1),'prefix quota')
    }
    return {basis,choices,skipped,checked,replacements}
  }
  let configurations=0,changed=0,discernible=0
  const all=[free,blocked,missing]
  for(let i=0;i<3**8;i++){
    const states=Array.from({length:8},(_,j)=>all[Math.floor(i/(3**j))%3])
    for(let k=1;k<=6;k++){
      const analysis=compare(states,k)
      const q1=preserve(states,k,'gaps')
      const q2=preserve(states,k,'original entries')
      check(q1.choices.length===k&&q2.choices.length===k,'anchor drift')
      check(q1.skipped.length===analysis.headBlocked,'skip conservation')
      check(q1.replacements.length<=analysis.reserve,'empty reserve')
      configurations++
      changed+=Number(q1.replacements.length!==q2.replacements.length)
      discernible+=Number(analysis.refillKnown>analysis.quotaKnown)
    }
  }
  const demo=[blocked,missing,blocked,free,free,free]
  return {synthetic:true,configurations,different_prefix_counts:changed,
   extra_capacity_under_known_full_refill:discernible,
   scenarios:{staticRank:compare(demo,3),onCertifiedGaps:preserve(demo,3,'gaps'),
    onOriginals:preserve(demo,3,'original entries')},
   notes:'Possible means candidate for verification only. Unknown rows remain unresolved. Synthetic indices start at zero. No optimization, empirical savings or eligibility inferred.'}
}

console.log(JSON.stringify(auditSchedule(),null,2))
