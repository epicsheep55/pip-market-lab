const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const {pathToFileURL}=require('node:url'),crypto=require('node:crypto')
const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const [pin,mode,where]=process.argv.slice(2)
assert(/^[0-9a-f]{64}$/.test(pin)&&['shots','all','first'].includes(mode)&&['stage','live'].includes(where))
const folder=where==='live'?path.resolve(__dirname,'../../../outputs/Pip-Day'):path.resolve(__dirname,'proof-'+pin.slice(0,12))
const file=path.join(folder,'Strategies.html')
assert.equal(crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex'),pin)
const uri=pathToFileURL(file).href
const stats={pin,where,mode,views:0,pages:0,errors:0,net:0,slider:0,labels:0,focus:0,panels:0,bounds:0}
async function inspect(b,width){
 const c=await b.newContext({viewport:{width,height:width<500?844:1000},deviceScaleFactor:1})
 const p=await c.newPage()
 const errors=[],network=[]
 p.on('pageerror',e=>errors.push(e.message))
 p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,250))})
 p.on('request',q=>network.push(q.url()))
 await p.route(/^https?:/,r=>{stats.net++;return r.abort()})
 await p.goto(uri)
 await p.evaluate(()=>document.fonts.ready)
 assert.deepEqual(errors,[])
 assert.equal(await p.locator('h1').count(),1)
 assert.equal(await p.locator('#period').inputValue(),'continuous')
 assert.equal(await p.locator('#cost').inputValue(),'standard')
 const shot=k=>p.screenshot({path:path.join(__dirname,pin.slice(0,12)+'-'+where+'-'+width+'-'+k+'.png'),fullPage:true})
 if(mode==='shots'||mode==='first')await shot('main')
 const boundary=async()=>{
  const errors=await p.evaluate(()=>{
   const checks=[...document.querySelectorAll('body,main,section,header,footer,table,aside,th,td,label:not(.sr),output,h1,h2,h3,p,.metric,.money,.panel,summary')]
   return checks.filter(el=>el.clientWidth&&(el.scrollWidth>el.clientWidth+2||el.getBoundingClientRect().left<-.75||el.getBoundingClientRect().right>innerWidth+1)).map(e=>[e.tagName,e.id,e.className,e.clientWidth,e.scrollWidth,e.innerText.slice(0,41)]).slice(0,7)
  })
  assert.deepEqual(errors,[],'width '+width+' '+JSON.stringify(errors));stats.bounds++
 }
 await boundary()
 await p.keyboard.press('Tab')
 assert.equal(await p.evaluate(()=>document.activeElement.className),'skip')
 await p.keyboard.press('Tab')
 assert.equal(await p.evaluate(()=>document.activeElement.id),'period')
 await p.keyboard.press('Tab')
 assert.equal(await p.evaluate(()=>document.activeElement.id),'cost')
 await p.keyboard.press('Tab')
 assert.equal(await p.evaluate(()=>document.activeElement.id),'month')
 stats.focus+=4
 await p.keyboard.press('Home')
 assert.equal(await p.locator('#month').inputValue(),'0')
 assert((await p.locator('#month').getAttribute('aria-valuetext')).includes('Apr 2024'))
 await p.keyboard.press('ArrowRight')
 assert((await p.locator('#month').getAttribute('aria-valuetext')).includes('May 2024'))
 await p.keyboard.press('End')
 assert((await p.locator('#month').getAttribute('aria-valuetext')).includes('Nov 2026'))
 stats.slider+=3
 for(const q of ['select','input[type=range]']){
  const ok=await p.locator(q).evaluateAll(els=>els.every(el=>el.labels.length===1&&el.labels[0].textContent.trim()))
  assert(ok);stats.labels++
 }
 const counts=await p.evaluate(full=>{
  const study=JSON.parse(document.querySelector('#study').textContent),$=id=>document.getElementById(id)
  let views=0
  const fail=m=>{throw Error(m)}
  const fmt=v=>v===null?'Unpriced':'$'+(v/study.scale).toFixed(2)
  for(const [id,cell]of Object.entries(study.cases)){
   if(!full&&id!=='continuous/standard')continue
   const [period,cost]=id.split('/')
   $('period').value=period;$('cost').value=cost
   $('cost').dispatchEvent(new Event('change'))
   const n=period==='continuous'?32:16
   const fields=[...document.querySelectorAll('.metric .money')].map(e=>e.textContent)
   const labels=[...document.querySelectorAll('.metric h3')].map(e=>e.textContent)
   if(JSON.stringify(labels)!==JSON.stringify(['Recovery','Breakout']))fail('legend')
   const accounts=[cell.recovery,cell.continuation]
   if(!fields.every((f,k)=>f===fmt(accounts[k].closing))||fields.length!==2)fail('cash')
   if($('calendar').querySelectorAll('tbody tr').length!==n||+$('month').value!==n-1)fail('clock')
   if(!$('gtitle')||!$('gdesc')||$('graph').querySelectorAll('polyline').length!==accounts.filter(x=>x.months).length)fail('chart')
   if($('sampling').hidden===Boolean(cell.monthly&&cell.monthly.available))fail('eligibility')
   if($('verdict').querySelectorAll('.test').length!==4)fail('fixed tests')
   if($('ledger').querySelectorAll('tbody tr').length!==11||$('holds').querySelectorAll('tbody tr').length!==4)fail('accounting')
   const rows=[...$('calendar').querySelectorAll('tbody tr')]
   for(let i=0;i<n;i++){
    const cells=[...rows[i].querySelectorAll('td')].map(e=>e.textContent)
    if(cells.length!==2)fail('table')
    for(let q=0;q<2;q++){
     const m=accounts[q].months
     if(cells[q]!==fmt(m?m.slice(0,i+1).reduce((x,y)=>x+y,study.initial):null))fail('monthly total')
    }
   }
   if(/NaN|undefined|Infinity|0 \/ 0/.test(document.body.innerText))fail('invalid text')
   if(document.documentElement.scrollWidth>innerWidth+1)fail('width '+innerWidth+' '+id)
   views++
  }
  return views
 },mode!=='first')
 stats.views+=counts
 await p.selectOption('#period','second');await p.selectOption('#cost','stress')
 await p.evaluate(()=>document.querySelectorAll('details').forEach(e=>e.open=true))
 await boundary()
 if(mode==='shots'&&[1440,390].includes(width))await shot('open')
 await p.selectOption('#cost','free')
 await boundary()
 if(width===1440){
   await p.setViewportSize({width:720,height:600})
   await p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))))
   await boundary()
 }
 assert.deepEqual(network,[uri]);assert.deepEqual(errors,[])
 stats.panels+=3
 await c.close()
 stats.pages++
}
withBrowser(async browser=>{
 const w=mode==='all'?[1440,1280,1180,1024,941,940,768,641,640,540,480,414,390,376,375,360,320,280]:[1440,390,320]
 for(const k of w)await inspect(browser,k)
 console.log(JSON.stringify(stats))
}).catch(e=>{console.error(String(e.stack).slice(0,1190));process.exitCode=1})
