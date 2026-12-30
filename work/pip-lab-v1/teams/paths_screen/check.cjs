'use strict'
// PIP-283. Offline release check against an independently sealed ledger.
const {assert,fs,path,digest,target,local,withBrowser,links,measures,keyboard}=require('../profit_review/browser.cjs')
const pin=process.argv[2]
assert.match(pin,/^[0-9a-f]{64}$/)
const prefix=pin.slice(0,12)
const doc=target('work/pip-lab-v1/runways/Draft-'+prefix+'.html',pin)
const root=path.join(__dirname,'../runway_ledger')
const inputs={'Reference.csv':'ba01f7b1286f3d982de1170d99897e48c4c3e83cdf58a176abac39d68dfb53e8',
 'Summary.csv':'7d0da8e15aca1054e362f7bb99811f6f555629c55266e8fc3248a5291097f99c'}
const receipt={task:'PIP-283',pin,startedUTC:new Date().toISOString(),inputs,reviewer:'paths_screen',
  reviewCode:digest(__filename),helper:digest(path.join(__dirname,'../profit_review/browser.cjs'))}
const read=name=>{
  const file=path.join(root,name)
  assert.equal(digest(file),inputs[name])
  const text=fs.readFileSync(file,'ascii').trim()
  assert(!text.includes('"'))
  const [hdr,...data]=text.split(/\r?\n/).map(r=>r.split(','))
  return data.map(r=>{
    assert.equal(r.length,hdr.length)
    return Object.fromEntries(hdr.map((h,i)=>[h,r[i]]))
  })
}
const ledger=read('Reference.csv'),summary=read('Summary.csv')
assert.equal(ledger.length,52800);assert.equal(summary.length,9600)
const subsets={all:'all',disjoint:'separate',common:'common',later:'late'}
const rules=['exhaustion','contributions','both']
const base=r=>[r.strategy,r.cost,r.path,r.years,r.spend,r.saving].join('|')
const grouped=new Map,answer=new Map
for(const r of ledger){
  const d=+r.years+ +r.spend
  assert.equal(+r.principal,40000+12*r.saving*r.years)
  assert(+r.start>=1928&&+r.start+d<=2024)
  for(const [name,yes] of Object.entries({all:true,common:+r.start<=1974,late:+r.start>=1958,separate:((+r.start-1928)%d===0)})){
    if(!yes)continue
    const k=base(r)+'|'+name
    if(!grouped.has(k))grouped.set(k,[])
    grouped.get(k).push(r)
  }
}
assert.equal(grouped.size,3200)
const rank=(v,p=2)=>v[Math.ceil(v.length*p/4)-1]
function scale(s,digits){
  const [whole,frac]=s.split('.')
  assert.match(s,/^\d+\.\d+$/)
  return Number(whole+frac.slice(0,digits))+(Number(frac[digits])>=5?1:0)
}
const asc=(a,b)=>a-b
let doubleRounded=0
for(const [k,g] of grouped){
  const [,,,years,spend,,window]=k.split('|')
  const starts=g.map(r=>+r.start).sort(asc),duration=+years+ +spend
  const valid=[]
  for(let i=1928;i+duration<=2024;i++){
    if(window==='late'&&i<1958||window==='common'&&i>1974)continue
    if(window==='separate'&&i!==1928+valid.length*duration)continue
    valid.push(i)
  }
  assert.deepEqual(starts,valid)
  const med=rank(g.map(r=>r.capital).sort(asc)),cap=scale(med,2),whole=scale(med,0)
  if(whole!==Math.round(cap/100))doubleRounded++
  answer.set(k,{starts,cap,whole,principal:+g[0].principal,limits:[]})
}
for(const s of summary){
  const k=base(s)+'|'+subsets[s.subset],g=grouped.get(k),a=answer.get(k),i=rules.indexOf(s.rule)
  assert(g&&i>=0&&!a.limits[i])
  const values=g.map(r=>r[s.rule]).filter(x=>x!=='').map(Number).sort(asc)
  const credit=Array(g.length-values.length).fill(0).concat(values)
  const gap=values.map(x=>Math.max(400000-x,0)).sort(asc)
  const qs=[1,2,3].map(p=>rank(credit,p)),counts=[400000,300000,200000].map(t=>values.filter(n=>n>=t).length)
  const bad=g.length-values.length
  assert.deepEqual([+s.histories,+s.impossible,+s.valid_zero],[g.length,bad,values.filter(v=>v===0).length])
  assert.deepEqual([+s.full,+s.outside_1000,+s.outside_2000],counts)
  for(let p=1;p<=3;p++){
    assert.equal(+s['limit_q'+p],qs[p-1])
    assert.equal(+s['usable_q'+p],Math.min(400000,qs[p-1]))
    assert.equal(s['gap_feasible_q'+p],gap.length?String(rank(gap,p)):'')
  }
  a.limits[i]=[...qs,bad,...counts,credit[0],credit.at(-1)]
}
const noDeposit=ledger.filter(r=>r.saving==='0')
const best=noDeposit.filter(r=>r.both!=='').sort((x,y)=>y.both-x.both)[0]
assert.equal(noDeposit.length,13200);assert.equal(+best.both,340598)
assert.equal(best.strategy,'Equity');assert.equal(+best.years,30);assert.equal(+best.start,1982)
const primary='Balanced|Base|observed|15|10|1000|all'
const main=grouped.get(primary),special=[1952,1976].map(start=>{
  const r=main.find(r=>+r.start===start)
  return [start,start+15,start+24,scale(r.capital,2),+r.both]
})
const survivors=main.filter(r=>r.both!=='').map(r=>400000-r.both).sort(asc)
assert.equal(survivors.length,53);assert.equal(rank(survivors),213820)
const middle=answer.get(primary).limits[2][1]
assert.equal(middle,142082);assert.equal(400000-middle,257918)
const raw=fs.readFileSync(doc.p,'utf8')
const embedded=JSON.parse(raw.match(/const dataset=(\{[^\n]+\})/)[1])
assert.deepEqual(embedded.special,special)
assert.equal(embedded.rows.length,3200)
const unique=new Set()
for(const [key,first,last,n,cap,...cells] of embedded.rows){
  assert(!unique.has(key));unique.add(key)
  const a=answer.get(key)
  assert.deepEqual([first,last,n],[a.starts[0],a.starts.at(-1),a.starts.length],key)
  assert.equal(cap,a.cap,key)
  assert.deepEqual(cells,a.limits,key)
}
receipt.audit={ledgerRows:ledger.length,groupCount:grouped.size,independentSummaryRows:summary.length,
  independentSummaryFields:summary.length*15,embeddedComparisons:grouped.size*31,
  centThenWholeDifferentFromDirectWhole:doubleRounded,
  noDeposits:{count:noDeposit.length,topBothCents:+best.both,start:+best.start},
  primary:{both:answer.get(primary).limits[2],gapAtMiddleCents:400000-middle,survivors:survivors.length,
  survivorsOnlyMedianGapCents:rank(survivors),selectedExamples:special}}
console.log('Verified independent summaries and embedded data',receipt.audit)
if(process.argv[3]==='data')process.exit(0)
const dollars=v=>'$'+Math.trunc(v).toLocaleString('en-US')
const cents=v=>dollars(v/100)+'.'+String(v%100).padStart(2,'0')
const samples=[
  primary+'|2','Balanced|Base|observed|15|10|0|all|2','Balanced|Stress|replace|15|10|1000|all|2',
  'Balanced|Base|observed|20|10|1000|all|2','Equity|Base|replace|15|10|0|common|2',
  'Equity|Base|observed|30|20|2000|separate|0','Equity|Base|observed|15|20|1000|all|2',
  'Cash|Base|observed|5|20|0|all|2','NoEquity|Stress|replace|5|10|500|late|1',
  'Reserve|Base|observed|10|20|2000|common|1','Balanced|Base|observed|15|10|1000|separate|2']
const sweep=[]
for(const key of grouped.keys()){
  const values=key.split('|')
  if(values[3]!=='15'||values[5]!=='1000')continue
  for(let j=0;j<3;j++)sweep.push(key+'|'+j)
}
assert.equal(sweep.length,480)
function capture(keys){
  const id=s=>document.getElementById(s)
  const text=s=>id(s).textContent
  return keys.map(key=>{
    if(key){
      const fields=['method','cost','path','years','spend','saving','window','limit']
      const tokens=key.split('|')
      for(const [i,f] of fields.entries())id(f).value=tokens[i]
      id('limit').dispatchEvent(new Event('change',{bubbles:true}))
    }
    const vals=Object.fromEntries(['scope','recipe','paid','support','short','fraction','wealth','fails',
      'warnings','perN','picked','quartiles'].map(k=>[k,text(k)]))
    vals.key=document.body.dataset.selection
    vals.exact=id('wealth').title
    vals.cells=Array.from(id('map').querySelectorAll('button'),b=>[b.dataset.x,b.dataset.y,b.textContent,b.title,b.className,b.getAttribute('aria-label')===b.title,b.getAttribute('aria-pressed')])
    vals.table=Array.from(id('limits').rows,tr=>Array.from(tr.cells,c=>c.textContent).slice(1))
    vals.incomes=Array.from(document.querySelectorAll('[data-income]'),b=>{
      b.click()
      return [b.dataset.income,text('passed'),text('success'),b.getAttribute('aria-pressed')]
    })
    return vals
  })
}
function verify(r,key){
  assert.equal(r.key,key)
  const parts=key.split('|'),j=+parts.pop(),a=answer.get(parts.join('|')),n=a.starts.length
  const [q1,q,q3,miss,...counts]=a.limits[j],failed=miss>=Math.ceil(n/2),use=Math.min(q,400000)
  assert.equal(r.paid,dollars(a.principal),key)
  assert.equal(r.wealth,dollars(Math.round(a.cap/100)),key)
  assert(r.exact.endsWith(cents(a.cap)))
  assert.equal(r.fails,miss+' / '+n)
  assert.equal(r.support,cents(use));assert.equal(r.short,failed?'Floor failed':cents(400000-use))
  assert(r.scope.includes(String(a.starts[0]))&&r.scope.includes(String(a.starts.at(-1))))
  assert(r.recipe.includes(dollars(+parts[5]))&&r.recipe.includes(parts[3]+' years'))
  assert(r.picked.includes(failed?'No valid middle draw':cents(q)))
  assert(r.quartiles.includes(cents(q1))&&r.quartiles.includes(cents(q3)))
  assert.equal(r.perN,n===1?'historical period':'historical periods')
  if(n===1){
    assert.equal(r.scope,'1928 start · 1 period');assert(r.warnings.includes('Only one'))
    assert(!r.picked.includes('1 periods'))
  }
  if(use===47)assert.equal(r.fraction,'<0.1%')
  else if(use===400000||use===0)assert.equal(r.fraction,(use/4000)+'%')
  else assert(Math.abs(parseFloat(r.fraction)-use/4000)<=0.050001)
  assert.equal(r.incomes.length,3)
  for(const [i,[income,passed,success,pressed]] of r.incomes.entries()){
    assert.equal(+income,i*1000);assert.equal(pressed,'true')
    assert.equal(passed,counts[i]+' of '+n)
    assert(success.includes(dollars(4000-i*1000))&&success.includes(parts[4]+' years'))
  }
  assert.deepEqual(r.table,a.limits.map(t=>[t[3]>=Math.ceil(n/2)?'—':cents(t[1]),t[4]+' / '+n]))
  assert.equal(r.cells.length,20)
  const seen=new Set()
  for(const [x,y,display,detail,style,labeled,pressed] of r.cells){
    let other=parts.slice()
    other[3]=y;other[5]=x;const k=other.join('|')
    assert(!seen.has(k));seen.add(k)
    const b=answer.get(k),m=b.starts.length,t=b.limits[j],v=t[1],unavailable=t[3]>=Math.ceil(m/2)
    assert(labeled&&detail.includes(dollars(+x)+' saved')&&detail.includes(y+' years'))
    assert(detail.endsWith(m+(m===1?' period.':' periods.')))
    assert(detail.includes(unavailable?'No feasible middle draw':cents(v)+' per month'))
    assert.equal(pressed,String(k===parts.join('|')))
    assert.equal(style,unavailable?'limited':v>=400000?'complete':'')
    const label=unavailable?'—':v>0&&v<100?'<$1':v>=1000000?'$'+(Math.round(v/10000)/10).toFixed(1)+'k':dollars(Math.round(v/100))
    assert.equal(display,label,key+' '+k)
  }
}
async function snapshot(page,name){
  const rel=prefix+'-'+name+'.png'
  await page.screenshot({path:path.join(__dirname,rel),animations:'disabled',fullPage:false})
  receipt.screens[rel]=digest(path.join(__dirname,rel))
}
async function screen(page,w){
  let checks=0
  async function shape(){
    const result=await measures(page)
    assert.deepEqual(result.issues,[],w+'px '+JSON.stringify(result.issues))
    checks++
    return result
  }
  const first=await shape()
  if(w===1280||w===320)await snapshot(page,'main-'+w)
  if(w===1280){
    receipt.links=(await links(page,doc)).map(x=>({path:x.hash?'#'+x.hash:x.path,label:x.label}))
    assert.equal(receipt.links.length,8)
    const focus=await keyboard(page)
    const bad=focus.filter(x=>!x.visible||!x.centered||!x.focusVisible||!(x.outline||x.boxShadow))
    assert.deepEqual(bad,[])
    receipt.keyboardStops=focus.length
    const twins=await page.locator('#twins tr').evaluateAll(rows=>rows.map(r=>Array.from(r.cells,c=>c.textContent)))
    assert.deepEqual(twins,special.map(([start,first,last,cap,both])=>[first+'–'+last,cents(cap),cents(both)]))
    const proof=await page.locator('#proof').textContent()
    for(const t of ['13,200','$3,405.98','US annual returns','1928 to 2023','No tax','No income or investment is verified'])assert(proof.includes(t),t)
  }
  for(const [i,id] of ['base','lump','hard','longer'].entries()){
    await page.click('#'+id)
    assert.equal(await page.inputValue('#saving'),i===1?'0':'1000')
    const chosen=answer.get(samples[i].slice(0,-2))
    assert.equal(await page.innerText('#passed'),chosen.limits[2][4]+' of '+chosen.starts.length)
    const actual=await page.evaluate(capture,[null])
    verify(actual[0],samples[i])
  }
  await page.click('#base')
  await page.focus('#map button[aria-pressed=true]')
  for(const [press,y,x] of [['ArrowRight','20','1000'],['ArrowUp','20','500'],['End','30','2000'],['Home','5','0']]){
    await page.keyboard.press(press)
    await page.keyboard.press('Enter')
    assert.equal(await page.inputValue('#years'),y)
    assert.equal(await page.inputValue('#saving'),x)
  }
  await page.selectOption('#method','Equity')
  await page.selectOption('#window','common')
  await page.selectOption('#path','replace')
  await page.click('[data-y="15"][data-x="0"]')
  verify((await page.evaluate(capture,[null]))[0],samples[4])
  await shape()
  if(w===375){
    await page.locator('.lead').scrollIntoViewIfNeeded()
    await snapshot(page,'positive-47c')
  }
  await page.selectOption('#spend','20')
  await page.selectOption('#window','separate')
  await page.selectOption('#path','observed')
  await page.selectOption('#limit','0')
  await page.click('[data-y="30"][data-x="2000"]')
  verify((await page.evaluate(capture,[null]))[0],samples[5])
  await shape()
  if(w===390){
    await page.locator('#grid').scrollIntoViewIfNeeded()
    await snapshot(page,'one-history')
  }
  await page.evaluate(()=>document.querySelectorAll('details').forEach(e=>e.open=true))
  for(const key of samples.slice(6)){
    verify((await page.evaluate(capture,[key]))[0],key)
    await shape()
  }
  return {width:w,checks,controls:first.controls}
}
receipt.screens={}
withBrowser(async browser=>{
  receipt.browser=browser.version()
  receipt.widths=[]
  for(const w of [1280,320,375,390,500,501,626,627,815,816,965,966]){
    const summary=await local(browser,doc,w,w>815?960:850,p=>screen(p,w))
    receipt.widths.push(summary)
    console.log('Responsive check',summary)
  }
  await local(browser,doc,1170,884,async p=>{
    for(let i=0;i<sweep.length;i+=30){
      const keys=sweep.slice(i,i+30)
      const records=await p.evaluate(capture,keys)
      records.forEach((record,i)=>verify(record,keys[i]))
    }
  })
  receipt.browserSweep={distinctGridViews:sweep.length,uniqueGridButtons:sweep.length*20,
    representativeFundingChecks:sweep.length*3,extraSelections:samples}
  receipt.passed=true
  receipt.completedUTC=new Date().toISOString()
  for(const [name,hash] of Object.entries(inputs))assert.equal(digest(path.join(root,name)),hash)
  const output=path.join(__dirname,'Receipt-'+prefix+'.json')
  fs.writeFileSync(output,JSON.stringify(receipt,null,2)+'\n')
  console.log('Verified',pin,digest(output))
}).catch(e=>{console.error(e);process.exitCode=1})
