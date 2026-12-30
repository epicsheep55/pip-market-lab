const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const {pathToFileURL}=require('node:url'),crypto=require('node:crypto')
const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const [digest,file,mode,location]=process.argv.slice(2)
assert(/^[0-9a-f]{64}$/.test(digest))
assert(['First.html','Start.html','Fixture.html'].includes(file))
assert(['basic','shots','all'].includes(mode))
assert(['stage','live'].includes(location))
const live=path.resolve(__dirname,'../../../outputs/Pip-Day')
const dir=location==='live'?live:path.resolve(__dirname,'proof-'+digest.slice(0,12))
const doc=path.join(dir,file)
assert.equal(crypto.createHash('sha256').update(fs.readFileSync(doc)).digest('hex'),digest)
const uri=pathToFileURL(doc).href
const report={digest,file,location,mode,sizes:0,views:0,controls:0,variants:0,anchors:0,requests:0}
const errors=[]
const take=(page,w,tab)=>page.screenshot({path:path.join(__dirname,digest.slice(0,12)+'-rest-'+location+'-'+w+'-'+tab+'.png'),animations:'disabled',fullPage:true})
async function examine(browser,width){
 const context=await browser.newContext({viewport:{width,height:width<500?844:1000},deviceScaleFactor:1})
 const page=await context.newPage()
 const seen=[]
 page.on('pageerror',e=>errors.push(e.message))
 page.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,238))})
 page.on('request',q=>seen.push(q.url()))
 await page.route(/^https?:/,route=>{errors.push('external resource');return route.abort()})
 await page.goto(uri)
 await page.evaluate(()=>document.fonts.ready)
 assert.deepEqual(errors.slice(0,3),[])
 assert.equal(await page.locator('html').getAttribute('data-ready'),'yes')
 assert.equal(await page.locator('[role=tab]').count(),5)
 assert.equal(await page.locator('#test').isVisible(),file==='Fixture.html')
 await page.locator('#go-decisions').focus()
 for(const [key,id]of [['ArrowLeft','sources'],['ArrowRight','decisions'],['ArrowRight','lots'],['End','sources'],['Home','decisions']]){
   await page.keyboard.press(key)
   assert.equal(await page.evaluate(()=>document.activeElement.id),'go-'+id)
   assert.equal(await page.locator('[role=tabpanel]:visible').getAttribute('id'),id)
   assert.equal(await page.locator('[aria-selected=true]').count(),1)
 }
 for(const id of ['decisions','lots','sizes','costs','sources']){
  await page.locator('#go-'+id).click()
  report.views++
  if(mode==='shots'&&(width===390||width===1440))await take(page,width,id)
  const count=await page.evaluate(({id,thorough})=>{
   const panel=document.getElementById(id)
   function need(cond,t){if(!cond)throw Error(id+' '+innerWidth+' '+t)}
   function fit(){
    need(document.documentElement.scrollWidth<=innerWidth+1,'wide '+document.documentElement.scrollWidth)
    const bad=[...document.querySelectorAll('.tr span,.pair b,.pair span,.period,.stat,.stat b,h2,nav,.collection a,.sectionHead,summary,.lead,.card')]
      .find(e=>e.offsetWidth&&e.clientWidth>0&&e.scrollWidth>e.clientWidth+2)
    need(!bad,'excess '+bad?.className+' '+bad?.textContent?.slice(0,85))
    const body=panel.innerText
    need(!/undefined|NaN|Infinity|(?:^|\s)null(?:$|\s)|\[object /i.test(body),'undefined metric')
    need(![...panel.querySelectorAll('.track i')].some(i=>!i.style.width||parseFloat(i.style.width)>100.0001||parseFloat(i.style.width)<0),'bar scale')
   }
   const details=[...panel.querySelectorAll('details')]
   details.forEach(d=>{d.open=true});fit();details.forEach(d=>{d.open=false})
   const selects=[...panel.querySelectorAll('select')]
   for(const s of selects)need(s.labels.length===1,'label')
   let tested=0
   function validate(){
    if(id==='decisions'&&D.decisions.votes){
      const x=D.decisions.votes
      need(panel.querySelectorAll('.timeline .period').length===D.decisions.periods,'period count')
      for(const [i,w]of D.decisions.windows.entries()){
       const raw=D.detail.windows.find(r=>r.index===w.index)
       const v=panel.querySelectorAll('.timeline .period')[i]
       need(v.querySelector('strong').textContent===num(raw?.totals.approved),'approvals')
       need(v.querySelector('.mark').textContent===num(w.rows),'reviews')
      }
      need(panel.querySelector('.lead .stat b').textContent===num(x.rows),'vote total')
    }else if(id==='costs'){
      const key='s'+val('costPrice')+'_w'+val('costWidth')+'_n'+({both:2,target:1,none:0}[val('costSetup')])+'_t'+val('tracker')
      const z=D.costs.thresholds[key],a=panel.querySelectorAll('.lead .stat b')
      need(a[0].innerText==='$'+(z.minimum/1e6).toFixed(6)&&a[1].innerText==='$'+(z.maximum/1e6).toFixed(6),'bounds')
      need(panel.querySelector('.lead h2').innerText.startsWith(z.feasible?'Some':'No'),'bounds label')
      if(D.costs.counts){
        const g=val('costSample'),k=val('quoteAsset')
        const q=D.costs.projections[g][k][key],n=D.costs.counts[g][k].n
        const r=[...panel.querySelectorAll('.meter .pair b')].map(z=>z.textContent)
        need(r.join(';')===[q.unknown,q.impossible,q.smaller,q.room].map(v=>ratio(v,n)).join(';'),'projection values')
      }
    }else if(id==='lots'&&D.quote_lots.groups){
      const z=D.quote_lots.groups[val('poolGroup')]['follow_up_'+val('lag')]
      need(panel.querySelectorAll('.lead .stat b')[1].innerText===ratio(z.same,z.attempts),'quantity')
      const q=panel.querySelectorAll('.group .pair b')
      need(q[2].textContent===ratio(z.full_bound_positive_before_deposits,z.full_bound_in_budget),'proceeds')
    }else if(id==='sizes'&&D.screen_size.groups){
      const q=D.screen_size.groups[val('sizeGroup')],z=q.profiles[val('sizeWidth')+'_'+val('sizeSetup')]
      need(panel.querySelectorAll('.lead .stat b')[1].innerText===ratio(z.recorded.unchanged,q.anchors),'size')
      need(panel.querySelectorAll('.group .pair b')[7].textContent===ratio(z.recorded.also_clears_ceiling,z.recorded.unchanged),'mark')
    }
    tested++
   }
   validate()
   if(selects.length){
    const start=selects.map(s=>s.value)
    const update=()=>selects[0].dispatchEvent(new Event('change',{bubbles:true}))
    if(thorough){
     function rec(j){
       if(j===selects.length){update();validate();return}
       for(const op of selects[j].options){selects[j].value=op.value;rec(j+1)}
     }
     rec(0)
    }
    for(const s of selects){
      for(const op of s.options){s.value=op.value;update();fit();validate()}
    }
    selects.forEach((s,i)=>s.value=start[i]);update()
   }
   return [selects.length,tested]
  },{id,thorough:mode==='all'&&[390,1440].includes(width)})
  report.controls+=count[0];report.variants+=count[1]
 }
 const hrefs=await page.locator('a:not([href^="#"])').evaluateAll(els=>els.map(a=>a.getAttribute('href')))
 assert.equal(hrefs.length,file==='Fixture.html'?0:10)
 for(const a of hrefs){
  assert(!a.includes(':')&&!a.startsWith('/'))
  assert(fs.statSync(path.resolve(live,decodeURIComponent(a))).isFile())
  report.anchors++
 }
 assert.deepEqual(seen,[uri])
 assert.deepEqual(errors.slice(0,3),[])
 await context.close()
 report.sizes++
}
withBrowser(async b=>{
 const sizes=mode==='all'?[1440,1144,1050,1049,920,811,810,670,581,580,482,425,390,375,350,320,280]:[1440,390,320]
 for(const width of sizes)await examine(b,width)
 console.log(JSON.stringify(report))
}).catch(e=>{console.error(String(e.stack).slice(0,1024));process.exitCode=1})
