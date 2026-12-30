'use strict'
const fs=require('node:fs'),path=require('node:path')
const {pathToFileURL}=require('node:url')
const assert=require('node:assert/strict')
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs')
const {layout,controls,focus}=require('./layout-v2.cjs')
const {load,compare,sha}=require('./contract.cjs')
const {extract}=require('./metrics.cjs')
const {supplement,verifySupplement}=require('./supplement.cjs')
const [mode,digest,receipt,name,stage]=process.argv.slice(2)
assert(/^[A-Za-z][A-Za-z0-9_-]{1,44}$/.test(name))
assert(['sample','full'].includes(stage))
const folder=path.join(__dirname,name)
fs.mkdirSync(folder)
const full=stage==='full'
const out={mode,digest,receipt,stage,checks:0,issues:[],browserErrors:[],blocked:0,mainRequests:0,
 views:[],combinations:0,reducedInput:[],keyboard:[],anchors:[],images:[],source:{},generated:{}}
for(const f of ['Scope.md','audit-v2.cjs','Mutations.json','contract.cjs','metrics.cjs','layout-v2.cjs','Challenge.json','supplement.cjs'])
 out.source[f]=sha(fs.readFileSync(path.join(__dirname,f)))
let doc,url
const widths=full?[320,342,359,360,369,370,371,374,375,389,390,393,412,430,480,536,574,575,576,600,639,640,680,704,720,748,767,768,780,799,800,801,810,840,884,900,924,960,989,990,991,1024,1138,1190,1216,1280,1366,1440,1566,1680]:[320,390,768,1280]
const problem=t=>{if(out.issues.length<140&&!out.issues.includes(t))out.issues.push(t)}
const verify=(x,t)=>{out.checks++;if(!x)problem(t)}
const exact=(c)=>c.days?'d'+c.days:c.group?'g'+c.group:c.cost?'c'+c.cost:c.id||c.href
async function openContext(b,w,h,touch){
 const ctx=await b.newContext({viewport:{width:w,height:h},screen:{width:w,height:h},
    isMobile:touch,hasTouch:touch,offline:true,deviceScaleFactor:1,reducedMotion:'reduce',
    locale:'en-US',colorScheme:'dark',serviceWorkers:'block',acceptDownloads:false})
 const p=await ctx.newPage()
 p.setDefaultTimeout(5000)
 const local=req=>req.url().split('#')[0]===url&&req.method()==='GET'&&req.resourceType()==='document'
 await ctx.route('**/*',route=>{if(local(route.request()))return route.continue();out.blocked++;return route.abort()})
 p.on('request',r=>{if(local(r))out.mainRequests++;else problem('unexpected request')})
 p.on('pageerror',()=>out.browserErrors.push('runtime'))
 p.on('console',m=>{if(m.type()==='error')out.browserErrors.push('console')})
 p.on('popup',()=>problem('new window'))
 p.on('download',()=>problem('download'))
 p.on('websocket',()=>problem('socket'))
 await p.goto(url,{waitUntil:'load'})
 await p.evaluate(async()=>{await document.fonts.ready})
 return {ctx,p}
}
async function screenshot(p,key,fullPage=false){
 const file=key+'.png'
 const bytes=await p.screenshot({fullPage,animations:'disabled'})
 fs.writeFileSync(path.join(folder,file),bytes,{flag:'wx'})
 out.images.push({file,sha256:sha(bytes),width:bytes.readUInt32BE(16),height:bytes.readUInt32BE(20)})
}
async function inspect(p,w,tag,horizon,filter,cost,probe,record=false) {
 const section=w+' '+tag
 const state=await p.evaluate(extract)
 const r=compare(doc,state,horizon,filter,cost)
 const more=await p.evaluate(supplement)
 const extra=verifySupplement(doc,more,horizon,filter,cost)
 r.checks+=extra.count
 r.errors.push(...extra.errors)
 for(const x of r.errors)problem(section+' '+x)
 out.checks+=r.checks
 if(probe){
   const q=await p.evaluate(layout)
   if(doc.mode==='mock'){
    // The fabricated file must identify itself and must not impersonate a historical record.
    if(q.issues.includes('historical scope missing above fold')){
     const label=await p.locator('.title .kicker').first().boundingBox()
     verify(/Invented prices/i.test(state.words)&&label!==null&&label.y<q.height,'mock scope')
     q.issues=q.issues.filter(m=>m!=='historical scope missing above fold')
    }
   }
   verify(q.width===w,'actual viewport '+section+' is '+q.width)
   for(const x of q.issues)problem(section+' '+x)
   if(record)out.views.push({...q,tag,rows:state.tickers.length})
   if(q.issues.length>0)out.reducedInput.push({width:w,tag,issues:q.issues.length})
 }
 if(out.issues.length&&!out.firstDiagnostic){
  const {words,...observed}=state
  out.firstDiagnostic={section,observed,more}
 }
 return state
}
async function press(p,c,byTouch){
 const match=p.locator(c)
 if(byTouch)await match.tap()
 else await match.click()
}
async function matrix(p,w,touch) {
 const groups=(await p.evaluate(controls)).filter(c=>c.group).map(q=>q.group)
 verify(groups.includes('all')&&groups.includes('index')&&groups.includes('sector')&&groups.includes('company'),'filter choices')
 for(const d of [21,63,252]){
  await press(p,'#horizons [data-days="'+d+'"]',touch)
  for(const g of groups){
   await press(p,'#groups button[data-group="'+g+'"]',touch)
   for(const k of ['stress','standard','low']){
    await press(p,'#costs [data-cost="'+k+'"]',touch)
    await inspect(p,w,d+'/'+g+'/'+k,d,g,k,true)
    out.combinations++
   }
  }
 }
}
async function traversal(p,w){
 const expected=await p.evaluate(controls)
 verify(expected.length>=12&&expected[0].id==='skip','skip link first')
 const keys=expected.map(exact)
 verify(new Set(keys).size===keys.length,'unique tab targets')
 const internal=expected.filter(q=>q.href)
 for(const c of internal){
  verify(/^#(board|method|evidence)$/.test(c.href),'local fragment '+c.href)
  verify(await p.locator(c.href).count()===1,'one destination '+c.href)
 }
 let d=63,g='all',k='standard',i=0
 const seen=[]
 const fresh=await p.evaluate(()=>document.activeElement.tagName)
 verify(fresh==='BODY','fresh document focus')
 for(const btn of expected) {
  await p.keyboard.press('Tab')
  const f=await p.evaluate(focus),key=exact(f)
  verify(key===exact(btn),'tab '+i+' '+key)
  seen.push(key)
  verify(f.hitscreen,'visible tab focus '+w+' '+key)
  verify(f.ring,'focus indicator '+key)
  if(f.days||f.group||f.cost){
    await p.keyboard.press(i%2?'Space':'Enter')
    d=+(f.days||d);g=f.group||g;k=f.cost||k
    verify(exact(await p.evaluate(focus))===key,'retained keyboard focus '+key)
    await inspect(p,w,'keyboard'+i,d,g,k,true)
  }
  i++
 }
 out.keyboard.push({w,seen})
}
async function anchor(p,w){
 const check=async id=>{
  await p.waitForFunction(x=>location.hash===x,'#'+id)
  verify((await p.evaluate(focus)).id===id,'anchor focus '+id)
  const b=await p.locator('#'+id).boundingBox()
  verify(b&&b.y>=-1&&b.y<=(await p.viewportSize()).height,'anchor visible '+id)
  out.anchors.push({w,id})
 }
 await p.keyboard.press('Tab')
 verify((await p.evaluate(focus)).id==='skip','skip target focus')
 await p.keyboard.press('Enter')
 await check('board')
 for(const id of ['evidence','method']){
   await p.locator('nav a[href="#'+id+'"]').click()
   await check(id)
 }
 await p.goBack()
 verify(p.url()===url+'#evidence','back to evidence')
 await p.goBack()
 verify(p.url()===url+'#board','back to board')
 await p.goForward()
 verify(p.url()===url+'#evidence','forward to evidence')
}
async function run(b){
 out.browser=b.version()
 for(const w of widths) {
   const touch=w<=820
   const height=w===320?640:w<=430?844:w<750?900:960
   const {ctx,p}=await openContext(b,w,height,touch)
   try{
    const x=await inspect(p,w,'initial',63,'all','standard',true,true)
    if([320,390,1280,1440].includes(w))await screenshot(p,'Initial'+w,w===390||w===1440)
    if(!full&&w===320&&out.issues.length)console.log('sample warning',out.issues.slice(0,13))
    const roles=await p.evaluate(()=>({
      tables:[...document.querySelectorAll('table')].map(t=>!!t.getAttribute('aria-label')&&t.querySelectorAll('thead th[scope="col"]').length>0),
      groups:[...document.querySelectorAll('[role="group"]')].map(t=>!!t.getAttribute('aria-label')),
      language:document.documentElement.lang,
      title:document.title,controls:[...document.querySelectorAll('button')].every(t=>t.hasAttribute('aria-pressed')),
      header:document.querySelector('h1 #as-of')!==null,
      fonts:document.fonts.check('16px Manrope'),main:document.querySelectorAll('main').length}))
    verify(roles.tables.length===2&&roles.tables.every(Boolean)&&roles.groups.length===3&&roles.groups.every(Boolean),'identifiable tables and groups')
    verify(roles.language==='en'&&roles.header&&roles.controls&&roles.main===1&&roles.title.includes(x.stamp)&&roles.fonts,'semantic checks '+w)
    if((full?[320,768,1440]:[320]).includes(w))await matrix(p,w,touch)
    else if(full){
     await press(p,'#horizons [data-days="252"]',touch)
     await press(p,'#costs [data-cost="stress"]',touch)
     await inspect(p,w,'stress annual',252,'all','stress',true)
    }
   }finally{await ctx.close()}
 }
 for(const w of (full?[320,768,1440]:[768])){
   for(const fn of [traversal,anchor]){
    const {ctx,p}=await openContext(b,w,780,false)
    try{await fn(p,w)}finally{await ctx.close()}
   }
 }
 verify(!out.browserErrors.length&&!out.blocked,'no blocked requests or console errors')
}
async function main(){
 try {
  doc=load(mode,digest,receipt)
  out.checks+=doc.counts
  out.generated=doc.digests
  url=pathToFileURL(doc.file).href
  await withBrowser(run)
  verify(sha(fs.readFileSync(doc.file))===digest,'changed file')
  verify(out.views.length===widths.length,'all widths')
 } catch(e){
  problem(('checker '+e.message).replace(/[a-zA-Z]:[\\/][^\s]+/g,'[local]').slice(0,235))
 }
 out.pass=out.issues.length===0
 const body=JSON.stringify(out,null,2)+'\n'
 fs.writeFileSync(path.join(folder,'Result.json'),body,{flag:'wx'})
 console.log('Result',sha(body),'pass',out.pass,'assertions',out.checks,'widths',out.views.length,
             'combinations',out.combinations,'issues',out.issues.length,out.issues.slice(0,9))
 if(!out.pass)process.exitCode=1
}
main().catch(()=>{console.error('Checker I/O failed');process.exitCode=1})
