function showCheckpoints(){
 const reports=d.checkpoints
 if(!reports)return
 const n=x=>x.toLocaleString('en-US')
 const pick=$('whenReview'),links=$('checkpointZip')
 const voters={RUG_GUARD:'Rug Filter',MACRO_CHIEF:'Risk Gate',MIGRATION:'Migration',WHALE_TRACKER:'Smart Money',VOLUME_ANALYST:'Volume Flow',LIQUIDITY_WARDEN:'Liquidity',X_SENTIMENT:'X',TG_SCANNER:'Telegram',DEV_WATCHER:'Dev Check',POSITION_SIZER:'Position Sizer',SNIPER_EXEC:'Sniper',EXIT_MANAGER:'Exit Manager'}
 const gates={start:'Public reviews',rug:'Rug Filter',migrated:'Migration',macro:'Market trend',chart:'Chart',holder:'Holder history',two_plus:'2 of 4 supporting signals',verified:'Full estimate with market price',impact:'Within 1% impact',cost:'At least 95% recovered',liquidity:'Recorded Liquidity YES',actual_macro:'Recorded Risk Gate YES'}
 const target=$('review')
 target.hidden=false
 links.href=reports.checks
 $('goFresh').hidden=false
 function pair(id,key,x){
  const cell=node('div','','rvData')
  cell.append(node('span',key),node('b',x))
  $(id).append(cell)
 }
 function valid(r){
  if(!r||!r.motor||!r.price||!r.markets||!r.roles||!Array.isArray(r.totals)||!Array.isArray(r.principal))return false
  let prev=r.records
  const safe=x=>Number.isSafeInteger(x)&&x>=0&&x<=r.records
  for(const key of Object.keys(gates)){
   const k=r.motor[key]
   if(!safe(k)||!safe(r.markets[key])||k>prev||r.markets[key]>k)return false
   prev=k
  }
  const p=r.price, w=r.motor, a=r.principal
  const sum=xs=>xs.reduce((t,x)=>t+x,0)
  const ballot=Object.keys(voters).map(k=>r.roles[k])
  return typeof r.full==='boolean'&&a.length===3&&r.totals.length===10&&
   [r.records,r.tokens,r.cycles,r.safety,r.absent,r.oversize,r.cleared,r.needs,r.fit,r.pairs,...ballot,...a,...r.totals,...Object.values(p)].every(safe)&&
   sum(r.totals)===r.records&&sum(r.totals.map((x,i)=>i*x))===sum(ballot)&&
   r.peak===(r.records?r.totals.findLastIndex(x=>x>0):null)&&
   !r.roles.POSITION_SIZER&&!r.roles.SNIPER_EXEC&&!r.roles.EXIT_MANAGER&&
   w.start===r.records&&w.rug===r.roles.RUG_GUARD&&w.actual_macro<=r.cleared&&r.cleared<=r.roles.MACRO_CHIEF&&
   sum(a)===r.pairs&&a[0]+a[1]===r.needs&&r.fit===0&&sum(Object.values(p))===w.two_plus&&
   w.cost===p.possible&&w.impact===w.cost+p.cost&&w.verified===w.impact+p.impact
 }
 for(const r of reports.blocks.slice().reverse()){
  const opt=node('option',r.label+(r.index?'':' · Earlier reader'))
  opt.value=String(r.index);pick.append(opt)
 }
 function draw(){
  const r=reports.blocks[Number(pick.value)]
  for(const k of ['reviewKpis','reviewSteps','reviewSize','votesPerRole','allSteps','whyVote','priceFinding','roomFinding'])$(k).replaceChildren()
  const stamp=$('reviewStamp')
  stamp.classList.remove('rvMissing')
  let ok=false
  try{ok=r&&!r.missing&&r.index===Number(pick.value)&&valid(r)}catch{}
  for(const k of ['reviewKpis','reviewPanel','recordedVotes'])$(k).hidden=!ok
  if(!ok){
   stamp.textContent=r?.missing?'This six-hour window has no verified results.':'The saved counts disagree. Results are unavailable for this window.'
   stamp.classList.add('rvMissing')
   return
  }
  const m=r.motor
  const stage=r.index?'Updated reader':'Earlier reader'
  stamp.textContent=stage+' · '+(r.full?'Complete window':'Incomplete coverage')+' · '+n(r.cycles)+' scans · '+n(r.tokens)+' tokens · '+n(r.records)+' reviews'
  if(!r.full)stamp.classList.add('rvMissing')
  function kpi(title,v,note){
   const cell=node('div','')
   cell.append(node('span',title),node('b',v),node('small',note))
   $('reviewKpis').append(cell)
  }
  kpi('Safety fields complete',n(r.safety),n(r.oversize)+' reports too large')
  kpi('Best recorded vote',r.peak===null?'—':r.peak+' / 12','Three checks need a wallet')
  kpi('Both risk votes YES',n(r.cleared),'Of all '+n(r.records)+' reviews')
  kpi('Buy and sell prices',n(r.pairs),'All amounts, before filters')
  function gate(key,label){
   const bar=node('div','','rvTrack'), line=node('div','','reviewRow'),tip=node('span','')
   line.append(node('span',label),node('b',n(m[key])))
   tip.style.width=(m.start?100*m[key]/m.start:0)+'%'
   bar.setAttribute('aria-hidden','true')
   bar.append(tip)
   $('reviewSteps').append(line,bar)
  }
  gate('start','All public reviews')
  gate('holder','Safety, migration, trend, chart and holders')
  gate('two_plus','Plus two supporting signals')
  gate('verified','Buy, resale and market prices available')
  gate('impact','Within 1% price impact')
  gate('cost','Within modeled cost limit')
  gate('actual_macro','Also cleared Liquidity and both risk votes')
  const p=r.price
  $('priceFinding').textContent=m.two_plus?'Price impact ruled out '+n(p.partial_impact+p.impact)+' of the '+n(m.two_plus)+' reviews that met the six conditions. In '+n(p.partial_impact)+' of those cases the check stopped before both prices arrived.':'No review had all six signals. The prices below cover the full window.'
  if(m.two_plus)$('priceFinding').append(document.createTextNode(' The size comparison uses all '+n(r.pairs)+' complete estimates.'))
  for(const [i,name]of ['42¢ target · 50¢ checked','62¢ target · 75¢ checked','82¢ target · 82¢ checked'].entries())pair('reviewSize',name,n(r.principal[i]))
  $('roomFinding').textContent=r.pairs?'The scanner tested higher amounts for the first two sizes. Adding fees to 82¢ would put the buy over budget. A smaller buy needs a fresh estimate.':'There were no complete estimates for this comparison.'
  $('whyVote').textContent='Each count is the number of YES votes across '+n(r.records)+' reviews. With swaps off, three checks must decline. The highest possible total is nine. The four supporting signals use Smart Money, Volume Flow and reconstructed price strength and pool stability.'
  for(const [k,name]of Object.entries(voters))pair('votesPerRole',name,n(r.roles[k]))
  for(const [k,name]of Object.entries(gates))pair('allSteps',name,n(r.motor[k])+' · '+n(r.markets[k])+' pools')
 }
 pick.addEventListener('change',draw)
 draw()
}
showCheckpoints()
function newReceipts(){
 const recent=d.newReports
 const pick=$('receiptChoice')
 $('replyCount').textContent=recent.assessments+' reviews · '+recent.distinct+' specialists'
 $('replyDate').textContent=recent.leads+' team leads · Through '+recent.last+' Israel time. One specialist can contribute to several reviews.'
 for(const [i,r]of recent.rows.entries()){
  const opt=node('option',r.when+' · '+r.title)
  opt.value=String(i);pick.append(opt)
 }
 function pickReport(){
  const r=recent.rows[Number(pick.value)]
  $('replyNote').textContent=r.note
  $('replyChain').textContent=r.teams.join(', ')+' → Director → Pip research'
 }
 pick.addEventListener('change',pickReport)
 pickReport()
}
newReceipts()
