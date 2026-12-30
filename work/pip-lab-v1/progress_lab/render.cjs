'use strict'
const fs=require('fs'),path=require('path'),assert=require('assert/strict'),crypto=require('crypto')
const {fileURLToPath,pathToFileURL}=require('url')
const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const [which,tag,level]=process.argv.slice(2)
const product='Progress.html'
assert((/^View-[a-f0-9]{12}\.html$/.test(which)||which===product)&&/^[a-zA-Z0-9]+$/.test(tag))
const file=path.join(__dirname,which===product?'../../../outputs/Pip-Strategies':'',which)
const href=pathToFileURL(file).href
const stamp=crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex')
const save=path.join(__dirname,tag)
fs.mkdirSync(save)
const checks=[],errors=[]
const json=n=>JSON.parse(fs.readFileSync(path.join(__dirname,'..',n),'utf8'))
const rates=json("teams/progress_review/Reference.json")
const records=json("teams/double_check/Results.json")
const comparisons=json("teams/progress_review/Scale.json")
async function run(b,w){
 const c=await b.newContext({viewport:{width:w,height:900},deviceScaleFactor:1,offline:true,serviceWorkers:'block',reducedMotion:'reduce',hasTouch:w<=500})
 try{
  const p=await c.newPage()
  p.setDefaultTimeout(4500)
  p.on('pageerror',e=>errors.push(String(e).slice(0,131)))
  p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,177))})
  p.on('request',q=>{if(q.url()!==href&&!q.url().startsWith('data:'))errors.push('unexpected request')})
  await p.goto(href)
  await p.evaluate(()=>document.fonts.ready)
  for(const u of await p.evaluate(()=>Array.from(document.links,l=>l.href)))assert(u.startsWith('file:')&&fs.existsSync(fileURLToPath(u)))
  const snapshot=async(id,selector,shot=true)=>{
   const result=await p.evaluate(()=>{
    const all=[...document.querySelectorAll('h1,h2,h3,dt,dd,label,.entry,.field,.stat,.stat strong,button,a,summary,.text,li,.intro,p,.seg,.space,.summary,.triplet>div,section,.rail,.options,.panel')]
    const bad=all.filter(el=>!el.matches(".sr,#skip:not(:focus)")&&el.clientWidth&&el.getClientRects().length&&el.scrollWidth>el.clientWidth+2)
    return {problems:bad.map(v=>v.nodeName+' '+v.textContent.slice(0,43)).slice(0,3),wid:document.documentElement.scrollWidth}
   })
   if(result.wid!==w||result.problems.length)errors.push([w,id,result])
   checks.push([w,id])
   if(shot&&[320,390,880,1440].includes(w)){
    await p.evaluate(key=>{if(key)document.querySelector(key).scrollIntoView({block:'start'});else window.scrollTo(0,0)},selector)
    await p.mouse.move(1,1)
    await p.screenshot({path:path.join(save,w+'-'+id+'.png'),fullPage:false})
   }
  }
  const press=async(id,ch)=>{
   const btn=p.locator('#'+id+' button[data-choice="'+ch+'"]')
   if(w<=500)await btn.tap()
   else{await btn.focus();await p.keyboard.press('Enter')}
   assert.equal(await btn.getAttribute('aria-pressed'),'true')
   assert.equal(await p.locator('#'+id+' button[aria-pressed=true]').count(),1)
  }
  const txt=key=>p.locator('#'+key).textContent()
  const asCash=s=>Number(s.replace(/[+$,]/g,'').replace('−','-'))
  const money=(v,d=4)=>(v==null?'Unknown':'$'+(v/1e6).toFixed(d))
  assert.equal(await txt('outcome'),'$8.62')
  assert.match(await txt('count'),/8\.9613.*47.*5.*16/)
  assert.equal(await txt('daily'),'≈ 25.99%')
  assert.equal(await p.locator('#method option').count(),13)
  assert(await p.evaluate(()=>Math.abs(document.querySelector('#stake+.marks span:last-child').getBoundingClientRect().right-document.querySelector('#stake').getBoundingClientRect().right)<1))
  await snapshot('home')
  await snapshot('test','#history')
  await snapshot('fees','#larger')
  await snapshot('links','#context')
  await p.keyboard.press('Tab')
  assert.equal(await p.evaluate(()=>document.activeElement.id),'skip')
  await p.keyboard.press('Enter')
  const slider=p.locator('#stake')
  await slider.focus()
  await p.keyboard.press('Home')
  for(const [stake,after,top,under,needed]of rates.tickets){
   if(stake>42)await p.keyboard.press('ArrowRight')
   assert.equal(await txt('unit'),stake+'¢')
   assert.equal(await txt('outcome'),'$'+(after/100).toFixed(2))
   assert((await txt('meaning')).replace(/,/g,'').includes(needed+'%'))
   assert((await txt('overall')).includes((stake/8).toFixed(2)+'%'))
   assert.equal(await p.locator('#extra').evaluate(x=>x.style.width),stake/16+'%')
  }
  for(const r of rates.net_whole_account_daily){
   await press('days',r.days)
   assert.equal(await txt('daily'),'≈ '+r.approximate_pct+'%')
  }
  const steady=await p.locator('#steady dd').allTextContents()
  assert.deepEqual(steady,rates.net_whole_account_monthly.map(x=>x.first_whole_day.toLocaleString('en-US')+' days'))
  await snapshot('fast','#questions',false)
  for(const tier of ['higher','lower','standard']){
   await press('cost',tier)
   const rows=comparisons.rates[tier].blocks.flatMap(v=>v.months)
   const labels=await p.locator('#calendars li b').allTextContents()
   assert.deepEqual(labels.map(asCash),rows.map(r=>Number(r.usd_rounded)))
   const blockNets=await p.locator('#calendars .space b').allTextContents()
   const sum=rows.reduce((a,b)=>a+b.net,0)
   const sorted=rows.map(v=>v.net).sort((a,b)=>a-b)
   const cards=await p.locator('#scaled strong').allTextContents()
   assert(Math.abs(asCash(cards[0])-sum/16e6)<0.005001)
   assert(Math.abs(asCash(cards[1])-(sorted[7]+sorted[8])/2e6)<0.005001)
   assert.equal(cards[2],'0 / 16')
   assert.equal(blockNets.length,3)
   assert((await txt('best')).replace(/,/g,'').includes((Math.abs(sum-sorted[15])/1e6).toFixed(2)))
   await snapshot('scale'+tier,null,false)
  }
  const rows=await p.evaluate(()=>{
   const results=[]
   for(const phase of ['validation','later'])for(const group of ['majors','solana']){
    document.querySelector('#when [data-choice="'+phase+'"]').click()
    document.querySelector('#market [data-choice="'+group+'"]').click()
    const m=document.getElementById('method')
    for(const opt of m.options){
     m.value=opt.value;m.dispatchEvent(new Event('change'))
     const key=group+'|'+opt.value+'|'+phase
     const fields=[...document.querySelectorAll('#metrics strong')].map(x=>x.textContent)
     const txt=document.getElementById('message').textContent
     const problem=[...document.querySelectorAll('#metrics>div,#history .rail,#history .track')].some(e=>e.scrollWidth>e.clientWidth+2)
     results.push({key,fields,txt,problem})
    }
   }
   return results
  })
  assert.equal(new Set(rows.map(x=>x.key)).size,52)
  for(const r of rows){
   const obs=records[r.key]
   assert.deepEqual(r.fields,[money(obs.peak),money(obs.end),money(obs.hold_sol)])
   assert.equal(r.txt.includes('canceled'),!!obs.canceled)
   assert.equal(r.txt.includes('incomplete'),obs.end==null)
   if(r.problem)errors.push([w,r.key,'metrics or bars overflow'])
   checks.push([w,r.key])
  }
  await p.locator('#method').selectOption('1')
  await snapshot('unknown','#history')
  await p.locator('#history summary').click()
  await p.locator('details.sources>summary').click()
  await snapshot('sources','#library',false)
 }finally{await c.close()}
}
withBrowser(async b=>{
 for(const w of level==='all'?[1440,1280,1150,1031,1030,920,881,880,811,810,781,780,711,710,690,688,630,541,540,501,430,408,407,390,367,355,350,320]:[1440,390,320])await run(b,w)
}).catch(e=>errors.push(e.stack.slice(0,704))).finally(()=>{
 fs.writeFileSync(path.join(save,'Check.json'),JSON.stringify({stamp,checks,errors},null,2),{flag:'wx'})
 console.log(stamp,checks.length,errors.length,JSON.stringify(errors.slice(0,3)))
 if(errors.length)process.exitCode=1
})
