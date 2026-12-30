const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict')
const {pathToFileURL,fileURLToPath}=require('node:url'),sha=b=>require('node:crypto').createHash('sha256').update(b).digest('hex')
const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const [kind,digest,mode]=process.argv.slice(2)
assert(['live','stage'].includes(kind) && /^[0-9a-f]{64}$/.test(digest) && ['all','shots','quick'].includes(mode))
const live=path.resolve(__dirname,'../../../outputs/Pip-Replay')
const folder=kind==='live'?live:path.join(__dirname,'preview-'+digest.slice(0,12))
const pageFile=path.join(folder,'Start.html'),url=pathToFileURL(pageFile).href
assert.equal(sha(fs.readFileSync(pageFile)),digest)
const record={digest,kind,mode,views:0,tabs:0,pools:0,exits:0,sizes:0,links:0,keyboard:0,network:0}
const errors=[]
async function run(browser,width){
 const ctx=await browser.newContext({viewport:{width,height:width>550?928:810},locale:'en-US',serviceWorkers:'block',offline:true,reducedMotion:'reduce'})
 const page=await ctx.newPage()
 page.setDefaultTimeout(4500)
 const hits=[]
 page.on('request',r=>hits.push(r.url()))
 page.on('pageerror',err=>errors.push(err.message))
 page.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,240))})
 await page.goto(url)
 await page.evaluate(()=>document.fonts.ready)
 assert.deepEqual(errors,[])
 assert.equal(await page.locator('html').getAttribute('data-ready'),'yes')
 assert.equal(await page.evaluate(()=>document.fonts.check("700 14px Manrope")),true)
 const iterate=mode==='all'&&[1440,525,320].includes(width)
 for(const tab of ['pool','exit','size']){
  const nav=page.locator('nav a[href="#'+tab+'"]')
  await nav.focus()
  await page.keyboard.press('Enter')
  await page.locator('#'+tab+':visible').waitFor()
  assert.equal(await nav.getAttribute('aria-current'),'page')
  assert.equal(await page.locator('.page:visible').count(),1)
  assert.equal(await page.locator('#'+tab+' select:visible').first().evaluate(s=>!!s.labels.length),true)
  const d=await page.evaluate(({tab,iterate})=>{
   const el=id=>document.getElementById(id)
   const out=el(tab+'-result')
   const selects=Array.from(el(tab).querySelectorAll('select'))
   const data=JSON.parse(el('data').textContent)
   const read=id=>el(id).value
   const test=(v,s)=>{if(!v)throw Error(s+' '+selects.map(x=>x.value).join('/')+' '+out.innerText.slice(0,146))}
   function fit(){
    test(document.documentElement.scrollWidth <= innerWidth+1,'horizontal page')
    for(const e of [el(tab),out,...el(tab).querySelectorAll('button,select,.stat,.numbers,.rail,.card,h1,h2,h3,dd,.notes,.log')]){
      test(e.clientWidth+2>=e.scrollWidth,'horizontal '+e.tagName+'.'+e.className)
    }
    for(const s of selects)test(s.labels.length===1&&s.getBoundingClientRect().height>=40,'form')
   }
   let cases=0
   function verify(){
    const msg=out.innerText
    test(msg.length>145&&!/NaN|Infinity|undefined|null|\[object/.test(msg),'unavailable')
    if(tab==='pool'){
     const z=data.periods[read('period')][read('date')].find(x=>x.input==read('ticket')&&x.accounts===read('setup')&&x.case===read('fees'))
     const q=z.single
     test(msg.includes((q.reserve/1e6).toFixed(4))&&msg.includes('Entry still blocked.'),'reserve')
     test(msg.includes((q.locked/1e6).toFixed(6)),'hold')
     test(msg.includes(q.result==='capacity'?'Over budget':q.result==='unpriced'?'Unknown':(q.spendable<0?'−':'+')+'$'+(Math.abs(q.spendable)/1e6).toFixed(6)),'pool')
     test(out.querySelectorAll('.rail').length===2,'bands')
    }else if(tab==='exit'){
     const q=data.stops.find(x=>x.principal==read('e-ticket')&&x.accounts===read('e-setup')&&x.cadence==read('cadence')).path
     test(out.querySelectorAll('.log').length===q.sales.length,'steps')
     test(msg.includes(q.conditional.remaining?'Unknown':'Closed at a loss'),'close')
     test(msg.includes((q.sales.reduce((v,s)=>v+s.credited-s.fee,0)/1e6).toFixed(6)),'sale cost')
     test(msg.includes((Math.abs(q.conditional.available_change)/1e6).toFixed(6)),'liquid')
    }else{
     const o=data.size.find(({example:x})=>x.plan==read('s-ticket')&&x.created===read('s-setup')&&x.width==read('width')&&Number(x.measure)==read('measure')&&x.rate==read('rate')).result
     test(msg.includes((o.final_raw/1e6).toFixed(6)),'final')
     test(msg.includes(o.state==='possible'?(o.necessary_reverse_raw/1e6).toFixed(6)+' USDC':'Impossible'),'size')
    }
    fit()
    cases++
   }
   function walk(i){
    if(i===selects.length){
      selects[i-1].dispatchEvent(new Event('change',{bubbles:true}))
      verify()
    }else{
      const pick=selects[i]
      for(let j=0;j<pick.options.length;j++){pick.selectedIndex=j;walk(i+1)}
    }
   }
   if(iterate)walk(0)
   else verify()
   el(tab).querySelector('button').click()
   test(selects.every(s=>s.selectedIndex===0),'reset')
   fit()
   return cases
  },{tab,iterate})
  assert.equal(d,iterate?{pool:72,exit:12,size:144}[tab]:1)
  record[tab+'s']+=d
  record.tabs++
  const select=page.locator('#'+tab+' select').first()
  await select.focus()
  await page.keyboard.press('ArrowDown')
  assert.equal(await select.evaluate(s=>s.selectedIndex),1)
  const button=page.locator('#'+tab+' button')
  await button.focus()
  await page.keyboard.press('Space')
  assert.equal(await select.evaluate(s=>s.selectedIndex),0)
  record.keyboard++
  if(mode==='shots'&&[1440,390].includes(width)){
   await page.evaluate(()=>{document.activeElement.blur();window.scrollTo(0,0)})
   await page.screenshot({path:path.join(__dirname,digest.slice(0,12)+'-'+width+'-'+tab+'.png'),fullPage:true,animations:'disabled'})
  }
 }
 const details=page.locator('summary')
 await details.focus();await page.keyboard.press('Enter')
 await page.locator('.sources a:visible').first().waitFor()
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true)
 const links=await page.locator('a').evaluateAll(nodes=>nodes.map(a=>a.getAttribute('href')).filter(t=>!t.startsWith('#')))
 for(const href of links){
   const p=path.resolve(href.startsWith('../')?live:folder,href)
   assert(!/[:?#]/.test(href)&&p.startsWith(path.resolve(__dirname,'../../..')+path.sep)&&fs.statSync(p).isFile(),href)
   record.links++
 }
 assert.deepEqual(errors,[])
 assert.deepEqual(hits,[url])
 await ctx.close()
 record.views++
}
withBrowser(async browser=>{
 for(const width of (mode==='all'?[1440,1280,1100,1061,1060,960,901,900,820,768,621,620,526,525,414,390,375,355,320,280]:[1440,390,320])){
  try{await run(browser,width)}catch(e){console.error('width',width);throw e}
 }
 console.log(JSON.stringify(record))
}).catch(err=>{console.error(err.stack.slice(0,1300));process.exitCode=1})
