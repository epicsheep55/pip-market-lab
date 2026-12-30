/* Pure offline review. Supply the text of Cost-proof.html to auditCostProof.
   The HTML file itself loads no code. Synthetic integers only.
   The only varying input in each sale record is the supported gross amount before the fixed fee. */
function auditCostProof(html) {
  let checks=0
  function verify(condition, label) {
    if(!condition) throw new Error(label)
    checks++
  }
  function estimate(extras, records=[]) {
    if(!Number.isSafeInteger(extras)||extras<0||Object.is(extras,-0)) return {kind:'input',fits:null,priced:null}
    const admitted=Array.from({length:7},(_,i)=>420000+i).filter(p=>p<=820000-extras)
    const fits=admitted.length
    if(!fits) return {kind:'cap',fits,priced:null}
    let unsupported=0,unknown=0,positive=0,flat=0,loss=0
    for(const p of admitted) {
      const matched=records.filter(item=>item && item.p===p && item.matched===true)
      if(matched.some(({g})=>g!=='unsupported'&&(!Number.isSafeInteger(g)||Object.is(g,-0)||g<0))) {unknown++;continue}
      const values=new Set(matched.map(item=>item.g))
      if(values.size!==1) { unknown++; continue }
      const g=values.values().next().value
      if(g==='unsupported') { unsupported++;continue }
      const change=(g-3000)-(p+extras)
      if(change>0) positive++
      else if(change===0) flat++
      else loss++
    }
    const priced=positive+flat+loss
    const kind=positive?'witness':priced===fits?'all':priced?'partial':unsupported===fits?'unsupported':'input'
    return {kind,fits,priced,unsupported,unknown,positive,flat,loss}
  }
  const record=(p,g,matched=true)=>({p,g,matched})
  const run=(...gs)=>estimate(399997,gs.map((g,i)=>record(420000+i,g)))
  const u='unsupported'
  const examples=[
    estimate(null),estimate(400001),run(u,u,u,u),run(822996,822997,822998),
    run(822996,822997,822998,823000),run(null,null,null,823001)
  ]
  verify(examples.map(e=>e.kind).join(',')==='input,cap,unsupported,partial,all,witness','six decisions')
  verify(examples[0].fits===null&&examples[1].fits===0&&examples[1].priced===null,'null, zero and not applicable')
  verify(examples[2].unsupported===4&&examples[2].loss===0,'unsupported prices')
  verify(examples[3].loss===3&&examples[3].unknown===1,'missing outcome')
  verify(examples[4].loss===3&&examples[4].flat===1,'tie in complete case')
  verify(examples[5].positive===1&&examples[5].unknown===3,'one proven example')
  verify(estimate(400000).fits===1&&estimate(399993).fits===7&&estimate(402997).fits===0,'opening edges')
  const base=[record(420000,822996),record(420001,822997),record(420002,822998)]
  const test=(...tail)=>estimate(399997,base.concat(tail))
  verify(test(record(420004,823010)).kind==='partial','over-cap record')
  verify(test(base[2]).kind==='partial','duplicate hides an amount')
  verify(test(record(420003,823000),record(420003,823000)).kind==='all','identical replay')
  verify(test(record(420003,823000),record(420003,823001)).kind==='partial','conflict')
  verify(test(record(420003,823000),record(420003,823001,false)).kind==='all','invalid replay')
  verify(test(record(420003,0)).loss===4,'genuine zero gross')
  verify(test(record(420003,823001)).positive===1,'one extra micro')
  verify(run(822998,822997).positive===1&&run(822997,822998).flat===2,'same gross values, different matching')
  for(const invalid of [null,undefined,NaN,Infinity,'823001','',true,-0,-1,823000.1,Number.MAX_SAFE_INTEGER+1]) {
    verify(test(record(420003,invalid)).kind==='partial','malformed amount')
  }
  const states=['unavailable','unsupported','loss','tie','gain']
  const matrix={}
  for(let n=0;n<625;n++) {
    const labels=Array.from({length:4},(_,i)=>states[Math.floor(n/5**i)%5])
    const gs=labels.map((label,i)=>[null,u,822996+i,822997+i,822998+i][states.indexOf(label)])
    const result=run(...gs)
    const count=k=>labels.filter(s=>s===k).length
    const priced=count('tie')+count('loss')+count('gain')
    const expected=count('gain')?'witness':count('unsupported')===4?'unsupported':
      !priced?'input':priced===4?'all':'partial'
    verify(result.kind===expected,'coverage state '+n)
    verify(result.positive===count('gain')&&result.flat===count('tie')&&result.loss===count('loss'),'signs '+n)
    verify(result.fits===4&&result.unknown===count('unavailable')&&result.unsupported===count('unsupported')&&result.priced===priced,'counts '+n)
    matrix[expected]=(matrix[expected]||0)+1
  }
  verify(matrix.witness===369&&matrix.all===16&&matrix.partial===224&&matrix.unsupported===1&&matrix.input===15,'combination counts')
  const cards=Object.fromEntries(Array.from(html.matchAll(/<article id="([a-z]+)"[^>]*>([\s\S]*?)<\/article>/g),m=>[m[1],m[2]]))
  verify(Object.keys(cards).length===6&&(html.match(/<article /g)||[]).length===6,'unique cases')
  for(const [key,words] of Object.entries({
    input:['Opening cost missing','Opening count unknown'],
    cap:['400,001','820,001','0 of 7 fit','does not apply'],
    unsupported:['cash change is unknown','0 of 4 priced','4 prices unsupported'],
    partial:['Three losses leave the answer open','3 of 4 priced','one unknown'],
    all:['4 of 4 priced','Three losses and one tie','823,000','820,000 after the fee'],
    witness:['1 of 4 priced','One gain and three unknowns','823,001','820,001 after the fee']
  })) for(const token of words) verify(cards[key]?.includes(token),key+' '+token)
  const fmt=n=>String(n).replace(/^(\d{3})(\d{3})$/,'$1,$2')
  const rows=Array.from(html.matchAll(/<div class="row">([\s\S]*?)<\/div>/g),m=>m[1])
  verify(rows.length===7,'seven opening rows')
  rows.forEach((r,i)=>{
    verify(r.includes('Amount '+fmt(420000+i))&&r.includes('Opening total '+fmt(819997+i)), 'opening '+i)
    verify(r.includes(i<4?'Gross sale needed for a gain '+fmt(822998+i):'Over cap by '+(i-3)),'boundary '+i)
    verify(i<4?!r.includes('Sale test excluded'):r.includes('Sale test excluded'),'sale eligibility '+i)
  })
  for(let i=0;i<3;i++) {
    const full='Gross sale '+fmt(822999+i)+'</h3><p>After fee '+fmt(819999+i)+'</p><p><strong>'+['Loss of 1 micro','Zero change, a tie','Gain of 1 micro'][i]
    verify(html.includes(full),'one-micro example '+i)
  }
  for(const token of ['lang="en"','name="viewport"','default-src \'none\'','No orders','Four of seven amounts fit','399,997','fee of 3,000 once','No deposits come back','outside the opening cap','Breaking even leaves no extra cash','@media(max-width:39rem)','grid-template-columns:1fr','overflow-wrap:anywhere','summary:focus-visible','@media print','<details open>','<summary>','822,996, 822,997 and 822,998']) verify(html.includes(token),token)
  verify(!/<(?:script|input|img|link|button|iframe|form|object|a)\b|(?:url\(|https?:|@import|\son\w+=)|\b(?:green|lime|profit|guaranteed|buy|sell|win rate)\b|display\s*:\s*none|text-overflow\s*:\s*ellipsis/i.test(html),'no action or clipping cues')
  verify((html.match(/<h1>/g)||[]).length===1,'one title')
  const ids=Array.from(html.matchAll(/\sid="([^"]+)"/g),m=>m[1])
  verify(ids.length===new Set(ids).size&&Array.from(html.matchAll(/aria-labelledby="([^"]+)"/g),m=>m[1]).every(id=>ids.includes(id)),'label links')
  return {checks,matrix}
}
/* Check that a changed sentence or appearance can't silently reverse the lesson. */
function challengeCostProof(html) {
  const original=auditCostProof(html)
  const challenges=[
  [
    "Opening count unknown",
    "0 of 7 fit"
  ],
  [
    "0 of 7 fit",
    "All seven fit"
  ],
  [
    "0 of 4 priced",
    "0 gains"
  ],
  [
    "cash change is unknown",
    "cash change is zero"
  ],
  [
    "3 of 4 priced",
    "4 of 4 priced"
  ],
  [
    "Three losses and one tie",
    "Four losses"
  ],
  [
    "One gain and three unknowns",
    "Four gains"
  ],
  [
    "1 of 4 priced",
    "0 of 4 priced"
  ],
  [
    "Gross sale 822,999",
    "Gross sale $0.82"
  ],
  [
    "Zero change, a tie",
    "Gain of 1 micro"
  ],
  [
    "Gain of 1 micro",
    "No money gained"
  ],
  [
    "Gross sale needed for a gain 823,001",
    "Gross sale needed for a gain 823,000"
  ],
  [
    "Opening total 820,001",
    "Opening total 820,000"
  ],
  [
    "@media(max-width:39rem)",
    "@media(max-width:1rem)"
  ],
  [
    "overflow-wrap:anywhere",
    "text-overflow:ellipsis"
  ],
  [
    "summary:focus-visible",
    "summary:hover"
  ],
  [
    "#324767",
    "green"
  ],
  [
    "No orders",
    "Buy"
  ],
  [
    "</article>",
    "<button>Trade</button></article>"
  ],
  [
    "No deposits come back",
    "All deposits come back"
  ],
  [
    "fee of 3,000 once",
    "fee of 3,000 twice"
  ],
  [
    "<details open>",
    "<details>"
  ]
]
  for(const [from,to] of challenges) {
    if(!html.includes(from)) throw new Error('Missing seed '+from)
    let refused=false
    try { auditCostProof(html.replace(from,to)) } catch {refused=true}
    if(!refused) throw new Error('Unchallenged change '+from)
  }
  return {...original,refused:challenges.length}
}
