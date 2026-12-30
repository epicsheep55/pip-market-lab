const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),{pathToFileURL,fileURLToPath}=require('node:url'),crypto=require('node:crypto')
const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const [dir,file,mode]=process.argv.slice(2)
assert(/^(?:live|preview-[a-f0-9]{12})$/.test(dir))
assert(/^(?:Preview|Checkpoint|Decisions|Start)[.]html$/.test(file))
assert(['all','shots','basic'].includes(mode))
const live=path.resolve(__dirname,'../../../outputs/Pip-Checks')
const src=dir==='live'?live:path.join(__dirname,dir)
const bytes=fs.readFileSync(path.join(src,file))
const digest=crypto.createHash('sha256').update(bytes).digest('hex')
if(dir!=='live')assert(dir.endsWith(digest.slice(0,12)))
const uri=pathToFileURL(path.join(src,file)).href
const summary={viewports:0,panels:0,fees:0,accounts:0,frames:0,windows:0,intervals:0,links:0,sha256:digest}
const failures=[]
async function check(browser,width){
 const context=await browser.newContext({viewport:{width,height:width<500?845:1000},deviceScaleFactor:1})
 const page=await context.newPage()
 const calls=[]
 page.on('pageerror',err=>failures.push(err.message))
 page.on('console',msg=>{if(msg.type()==='error')failures.push(msg.text().slice(0,195))})
 page.on('request',r=>calls.push(r.url()))
 await page.goto(uri)
 await page.evaluate(()=>document.fonts.ready)
 assert.deepEqual(failures.slice(0,2),[])
 assert.equal(await page.locator('html').getAttribute('data-ready'),'yes')
 const all=mode==='all'||mode==='shots'
 for(const screen of ['holds','costs','votes','prices']){
  await page.locator('nav a[href="#'+screen+'"]').click()
  await page.waitForSelector('#'+screen+':visible')
  await page.waitForSelector('nav [aria-current="page"][href="#'+screen+'"]')
  await page.evaluate(()=>window.scrollTo(0,0))
  const bad=await page.evaluate(()=>{
   const dom=document.documentElement
   if(dom.scrollWidth>innerWidth+1)return ['doc too wide',dom.scrollWidth,innerWidth]
   const elements=Array.from(document.querySelectorAll('main *:not(svg *):not(svg):not(.sr), header *:not(svg *):not(svg)')).filter(v=>v.clientWidth>0&&v.scrollWidth>v.clientWidth+2&&v.tagName!=='SELECT'&&v.tagName!=='INPUT')
   if(elements.length)return elements.slice(0,4).map(e=>[e.tagName,e.id,e.className,e.scrollWidth-e.clientWidth,e.innerText.slice(0,50)])
   if(/NaN|Infinity|undefined|\[object Object\]|null%/.test(document.body.innerText))return ['bad value']
   if(![...document.querySelectorAll('label select')].every(x=>x.labels.length))return ['label']
   return []
  })
  if(bad.length)throw Error(JSON.stringify({screen,width,bad}))
  if([390,1440].includes(width)&&mode==='shots')await page.screenshot({path:path.join(__dirname,digest.slice(0,12)+'-'+width+'-'+screen+'.png'),fullPage:true,animations:'disabled'})
  summary.panels++
  if(screen==='holds'){
   const count=await page.evaluate(({full})=>{
    let count=0,frames=0
    for(const item of D.groups)for(const scenario of Object.keys(item.costs)){
     el('market').value=item.id;el('cost').value=scenario;el('cost').dispatchEvent(new Event('change'))
     const q=item.costs[scenario].renew
     if(q.gap&&(!el('verdict').textContent.includes(q.gap.symbol.slice(0,-4))||!el('final').textContent.includes('Unpriced')))throw Error('gap')
     if(!q.gap&&!el('final').textContent.includes(cash(8e6+q.net)))throw Error('cash')
     if(el('cuts').children.length!==7||el('yardsticks').children.length!==5)throw Error('cards')
     if(document.documentElement.scrollWidth>innerWidth+1)throw Error('hold overflow '+innerWidth)
     const stops=full?q.ledger.map((v,i)=>i):[0,q.sales-1].filter(i=>i>=0&&i<q.sales)
     for(const i of stops){
      el('sale').value=i+1;el('sale').dispatchEvent(new Event('input'));frames++
      const q1=el('trade').innerText,t=q.ledger[i]
      if(!q1.includes(signed(t[9],6))||!q1.includes(cash(t[11],4))||!q1.includes(date(t[3])))throw Error('sale')
     }
     if(/NaN|Infinity/.test(el('curve').innerHTML))throw Error('chart')
     count++
    }
    return {count,frames}
   },{full:mode==='all'&&[390,1440].includes(width)})
   summary.accounts+=count.count;summary.frames+=count.frames
   await page.locator('#sale').focus();await page.keyboard.press('Home')
   assert.equal(await page.locator('#sale').inputValue(),'1')
  }else if(screen==='costs'){
   summary.fees+=await page.evaluate(()=>{
    let count=0
    for(const r of D.grid){
     el('setup').value=r.setup;el('bytes').value=r.size;el('ticket').value=r.plan;el('pressure').value=r.schedule
     el('pressure').dispatchEvent(new Event('change'))
     if(el('target').textContent!==percentage(r.target)||!el('waterfall').innerText.includes(units(r.principal)))throw Error('fee selection')
     if(document.documentElement.scrollWidth>innerWidth+1)throw Error('fees overflow '+r.id+' '+innerWidth)
     if(!el('matrix').querySelector('.chosen').innerText.includes(setups[r.setup]))throw Error('selected route')
     if(r.failures.length&&el('target').textContent!=='Blocked')throw Error('refusal')
     count++
    }
    return count
   })
  }else if(screen==='votes'){
   summary.windows+=await page.evaluate(()=>{
    for(const [i,v] of D.windows.entries()){
     el('window').value=i;el('window').dispatchEvent(new Event('change'))
     if(el('agents').children.length!==12||el('funnel').querySelectorAll('meter').length!==4)throw Error('voters')
     if(document.documentElement.scrollWidth>innerWidth+1)throw Error('votes overflow')
     const n=v.all.rows
     for(const [j,k]of Object.keys(labels).entries()){
       if(el('agents').querySelectorAll('meter')[j].value!==n-v.all.negative[k])throw Error('count')
     }
    }
    return D.windows.length
   })
  }else if(screen==='prices'){
   summary.intervals+=await page.evaluate(()=>{
    for(const [i,x]of D.future.entries())for(const k of ['primary','secondary']){
      el('block').value=i;el('horizon').value=k;el('horizon').dispatchEvent(new Event('change'))
      if(document.documentElement.scrollWidth>innerWidth+1)throw Error('prices overflow')
      if(el('forwardResult').querySelectorAll('meter').length!==6||el('forwardResult').innerText.includes('undefined'))throw Error('rates')
    }
    return 2*D.future.length
   })
  }
 }
 await page.locator('.sources summary').click()
 const interested=await page.locator('a[href]:not([href^="#"])').evaluateAll(links=>links.map(a=>a.getAttribute('href')))
 for(const link of interested){
   assert(/^[a-zA-Z0-9./_-]+$/.test(link))
   let f=path.resolve(live,link)
   if(link==='manrope-LICENSE.txt')f=path.resolve(src,link)
   assert(fs.statSync(f).isFile(),f)
   summary.links++
 }
 await page.goBack()
 await page.waitForSelector('#votes:visible')
 assert.deepEqual(calls,[uri])
 await context.close();summary.viewports++
}
withBrowser(async b=>{
 const widths=mode==='all'?[1440,1260,1051,1024,941,806,805,768,526,525,414,390,375,350,320,280]:[1440,390,320]
 for(const width of widths)await check(b,width)
 assert.deepEqual(failures.slice(0,2),[])
 console.log(JSON.stringify(summary))
}).catch(e=>{console.error(String(e.stack).slice(0,990));process.exitCode=1})
