/* Independent, synthetic coverage challenge. No observation files or services.
   Each key is one of the four previously supported hypothetical purchase paths.
   A match is valid only when the exact amount, timing and identity have been verified separately. */
function checkLinkedCoverage() {
  const initial=['JUP-via','PYTH-via','RAY-via','RAY-direct']
  const supported=new Set(initial)
  const letters=['unreported','not-modeled','matched']
  const counts={none:0,one:0,two:0,three:0,four:0,pairedRay:0}
  let checks=0
  const requireCheck=(v,msg)=>{checks++;if(!v)throw Error(msg)}
  function review(rows) {
    if(rows.some(r=>!supported.has(r.key)||!letters.includes(r.status)))throw Error('unlinked row')
    const resolved=initial.map(key=>{
      const linked=rows.filter(r=>r.key===key&&r.sameSize&&r.sameCurrency&&r.later&&r.linked)
      const status=[...new Set(linked.map(r=>r.status))]
      return status.length===1?status[0]:'unreported'
    })
    const matches=initial.filter((_,i)=>resolved[i]==='matched')
    return {covered:matches.length,failedModel:resolved.filter(s=>s==='not-modeled').length,
      unknown:resolved.filter(s=>s==='unreported').length,
      assets:new Set(matches.map(k=>k.split('-')[0])).size,
      paired:matches.includes('RAY-via')&&matches.includes('RAY-direct')?1:0}
  }
  const linked=(key,status='matched')=>({key,status,sameSize:true,sameCurrency:true,later:true,linked:true})
  const all=initial.map(k=>linked(k))
  for(let n=0;n<81;n++){
    const states=initial.map((_,i)=>Math.floor(n/3**i)%3)
    const rows=states.map((state,i)=>linked(initial[i],letters[state]))
    const v=review(rows)
    const paired=Number(states[2]===2&&states[3]===2)
    requireCheck(v.covered===states.filter(x=>x===2).length,'support')
    requireCheck(v.unknown===states.filter(x=>x===0).length,'unknown')
    requireCheck(v.failedModel===states.filter(x=>x===1).length,'unsupported')
    requireCheck(v.unknown+v.failedModel+v.covered===4,'closed count')
    requireCheck(v.paired===paired&&v.assets===v.covered-paired,'pair and distinct assets')
    counts[['none','one','two','three','four'][v.covered]]++
    counts.pairedRay+=v.paired
  }
  const wrong=fn=>{try{fn()}catch{return true}return false}
  requireCheck(wrong(()=>review([linked('PYTH-direct')])),'earlier direct PYTH unsupported')
  requireCheck(wrong(()=>review([linked('JUP-direct')])),'earlier direct JUP unsupported')
  requireCheck(review(all.concat(all)).covered===4,'duplicates')
  requireCheck(review(all.concat(linked('RAY-direct','not-modeled'))).paired===0,'conflicts')
  for(const key of ['sameSize','sameCurrency','later','linked']) {
    const changed=all.map(r=>({...r}))
    changed[3][key]=false
    const result=review(changed)
    requireCheck(result.covered===3&&result.paired===0&&result.unknown===1,'invalid link '+key)
  }
  requireCheck(review(all.slice(0,2)).assets===2&&review(all.slice(2)).assets===1,'equal counts')
  requireCheck(review(all.slice(0,2)).paired===0&&review(all.slice(2)).paired===1,'same paths, different pair')
  return {checks,counts}
}
/* Frozen coverage statement only. No price, order or personal activity records.
   Call challengeTimedCoverage(html) with the text of Timed-coverage.html. */
function auditTimedCoverage(html) {
  let checks=0
  const check=(v,msg)=>{if(!v)throw Error(msg);checks++}
  const tokens=['JUP','PYTH','RAY']
  const latest=new Set(['JUP-via','PYTH-via','RAY-via','RAY-direct'])
  const windows=[null,latest]
  const slots=windows.length*tokens.length
  let comparable=0,paths=0
  for(const known of windows) {
    if(known===null)continue
    paths+=known.size
    comparable+=tokens.filter(token=>known.has(token+'-direct')&&known.has(token+'-via')).length
  }
  const cards=Object.fromEntries(Array.from(html.matchAll(/<article id="([a-z]+)">([\s\S]*?)<\/article>/g),m=>[m[1],m[2]]))
  check((html.match(/<article /g)||[]).length===5&&Object.keys(cards).length===5,'unique cards')
  for(const token of tokens){
    const block=cards[token.toLowerCase()]
    check(block.includes('<h3>'+token+'</h3>'),'identity')
    check(block.includes('Through wrapped SOL</strong>Later estimate available'),'wrapped')
    const direct=latest.has(token+'-direct')
    check(block.includes('Direct</strong>'+(direct?'Later estimate available':'No timed estimate')),'direct')
    check(block.includes(direct?'Two paths. One comparison possible.':'One path. No comparison.'),'paired')
  }
  const elapsed=1020
  check(elapsed%60===0&&html.includes(elapsed/60+' minutes later')&&cards.latest.includes('1,020 seconds apart'),'elapsed')
  check(cards.latest.includes(latest.size+' of '+tokens.length*2+' paths'),'latest paths')
  check(cards.latest.includes('1 of 3 tokens had both estimates.'),'latest comparisons')
  check(cards.both.includes(paths+' of '+slots*2+' planned paths'),'planned paths')
  check(cards.both.includes(comparable+' of '+slots+' planned comparisons'),'planned comparisons')
  for(const text of ['No orders were attempted in these studies','no evidence of a user transaction','Only RAY had both alternatives','A missing estimate leaves the result unknown','cannot establish a fill','first window had no usable observations','already included','six of seven pools','Direct JUP lacked support at the proposed size','PYTH–USDC pool began near a guard boundary','immediate calculation and later estimates describe the same four paths','1a and 1b remain unavailable','default-src \'none\'','@media(max-width:46rem)','grid-template-columns:1fr','@media print','summary:focus-visible','overflow-wrap:anywhere','lang="en"'])check(html.includes(text),text)
  check(!/<(?:script|input|img|link|button|iframe|form|object|a)\b|url\(|https?:|@import|\son\w+=|display\s*:\s*none|text-overflow\s*:\s*ellipsis|\$|\d% (?:gain|profit)/i.test(html),'read-only coverage')
  const ids=Array.from(html.matchAll(/\sid="([^"]+)"/g),m=>m[1])
  check(ids.length===new Set(ids).size&&Array.from(html.matchAll(/aria-labelledby="([^"]+)"/g),m=>m[1]).every(id=>ids.includes(id)),'accessible reference')
  return checks
}
function challengeTimedCoverage(html) {
  const mutations=[
    ['Only RAY had both alternatives','Only PYTH had both alternatives'],
    ['No timed estimate','Later estimate available'],
    ['Two paths. One comparison possible.','Two paths. No comparison.'],
    ['1,020 seconds','1,200 seconds'],['17 minutes','20 minutes'],
    ['4 of 6 paths','4 of 7 paths'],['4 of 12 planned paths','8 of 12 planned paths'],
    ['1 of 6 planned comparisons','2 of 6 planned comparisons'],
    ['1a and 1b remain unavailable','1a and 1b returned zero prices'],
    ['No orders were attempted in these studies','Four orders filled'],
    ['A missing estimate leaves the result unknown','An omission means a loss'],
    ['already included','not included'],['<article id="jup">','<article id="pyth">'],
    ['summary:focus-visible','summary:hover'],['overflow-wrap:anywhere','text-overflow:ellipsis']
  ]
  const coverageChecks=auditTimedCoverage(html)
  for(const [from,to] of mutations) {
    if(!html.includes(from)) throw new Error('Missing seed '+from)
    let rejected=false
    try{auditTimedCoverage(html.replace(from,to))}catch{rejected=true}
    if(!rejected) throw new Error('Escaped mutation '+from)
  }
  const synthetic=checkLinkedCoverage()
  return {coverageChecks,syntheticChecks:synthetic.checks,variants:81,rejected:mutations.length}
}
