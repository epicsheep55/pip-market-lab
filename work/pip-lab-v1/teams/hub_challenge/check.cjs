'use strict'
// PIP-242. Review pinned, self-contained previews in an isolated offline context.
const {path,fs,assert,sha,digest,target,local,withBrowser,links,measures,keyboard}=require('../profit_review/browser.cjs')
const {evidence,studies,pins}=require('./evidence.cjs')
const {createHash}=require('node:crypto')
const [file,pin,mode='check']=process.argv.slice(2)
assert.ok(['record','check','initial'].includes(mode))
const test=target(file,pin), initial=mode==='initial',record=mode!=='check'
const root=path.resolve(__dirname,'../../../..'),work=path.resolve(__dirname,'../../explore')
assert.equal(test.p,path.resolve(work,'Draft-'+pin.slice(0,12)+'.html'))
const markers=pin.slice(0,12)
const picture=(name)=>path.resolve(__dirname,markers+'-'+name+'.png')
const text=file=>fs.readFileSync(file,'utf8'),object=file=>JSON.parse(text(file))
const guard=(pathName,bytes)=>{
 if(!record)return
 if(!fs.existsSync(pathName))fs.writeFileSync(pathName,bytes,{flag:'wx'})
 assert.equal(digest(pathName),sha(bytes),'changed receipt '+path.basename(pathName))
}
const brief={candidate:file,sha256:pin,claim:'PIP-242 offline display and source consistency',inputsSha256:digest(path.join(__dirname,'Sources.json')),sourceCount:Object.keys(pins).length,software:{checks:digest(__filename),evidence:digest(path.join(__dirname,'evidence.cjs'))}}
const nav=['compare','target','markets','scans','creative']
const navElement=(p,name)=>p.locator('#pages a[href="#'+name+'"]')
const one=(p,id)=>p.locator('#'+id)
const show=(p,name)=>p.evaluate(n=>document.querySelector('#pages [href="#'+n+'"]').click(),name)
const write=()=>guard(path.resolve(__dirname,'UI-'+markers+'.json'),JSON.stringify(brief,null,2)+'\n')
const under=(p,base=root)=>{const rel=path.relative(base,p);return !!rel&&!rel.startsWith('..')&&!path.isAbsolute(rel)}
function integrity(){
 const source=text(test.p),manifest=object(test.p.replace(/html$/,'json'))
 assert.equal(manifest.content,pin)
 assert.equal(manifest.target,'Explore.html')
 const js=[...source.matchAll(/<script>([\s\S]*?)<\/script>/g)]
 assert.equal(js.length,1)
 const hashed=createHash('sha256').update(js[0][1]).digest('base64')
 assert.ok(source.includes("script-src 'sha256-"+hashed+"'")&&source.includes("base-uri 'none'")&&source.includes("form-action 'none'"))
 assert.ok(!/\b(?:fetch|WebSocket|XMLHttpRequest|EventSource|sendBeacon|serviceWorker|localStorage|indexedDB|setInterval)\b/.test(js[0][1]))
 const doc=source.split('<script>')[0]
 assert.ok(!/<(?:link|iframe|embed|object|form|video|audio)\b|\bsrc\s*=|(?:http-equiv="refresh")|@import\b/i.test(doc))
 const manifestFiles=Object.entries(manifest.inputs)
 const stale=[]
 for(const [k,h] of manifestFiles){
  const q=path.resolve(root,k)
  assert.ok(under(q)&&fs.statSync(q).isFile())
  if(digest(q)!==h)stale.push(k)
 }
 if(!initial)assert.deepEqual(stale,[])
 const at=path.join(root,'outputs','Pip-Strategies'),expected=new Set(),localTargets=new Set()
 const rewritten=source.replace(/href="([^"]+)"/g,(all,raw)=>{
  if(raw.startsWith('#')){localTargets.add(raw);return all}
  assert.ok(!/[:?#\\]|^\/|^\/\//.test(raw))
  const q=path.resolve(work,decodeURIComponent(raw))
  assert.ok(under(q)&&fs.statSync(q).isFile()&&fs.realpathSync(q).toLowerCase()===q.toLowerCase())
  expected.add(path.relative(root,q).replaceAll('\\','/'))
  return 'href="'+(path.dirname(q)===at?'./':'')+path.relative(at,q).replaceAll('\\','/')+'"'
 })
 assert.deepEqual([...expected].sort(),manifest.links)
 const delivery=sha(rewritten),base=path.join(work,'Delivery-'+delivery.slice(0,12))
 assert.equal(digest(base+'.html'),delivery)
 const m=object(base+'.json')
 assert.deepEqual(m,{...manifest,content:delivery})
 return {previewManifest:digest(test.p.replace(/html$/,'json')),scriptSHA256Base64:hashed,
  inputs:manifestFiles.length,staleBuilderFiles:stale,linksIncludingNoscript:[...source.matchAll(/href="/g)].length,
  distinctFiles:expected.size,fragmentTargets:[...localTargets],stagedHash:delivery,stagedMetadata:digest(base+'.json'),
  onlyRelativePathChanges:true}
}
async function fallback(browser){
 const c=await browser.newContext({viewport:{width:320,height:660},offline:true,serviceWorkers:'block',acceptDownloads:false,javaScriptEnabled:false})
 try{
  const p=await c.newPage(),out=[]
  await c.route('**/*',r=>r.request().url()===test.href?r.continue():r.abort())
  p.on('request',r=>{if(r.url()!==test.href&&!r.url().startsWith('data:'))out.push(r.resourceType())})
  await p.goto(test.href,{waitUntil:'load'})
  const msg=await p.locator('noscript').innerText()
  assert.match(msg,/enable javascript/i)
  const dest=await p.locator('noscript a').getAttribute('href')
  assert.equal(path.resolve(work,dest),path.resolve(__dirname,'../chart_data/README.md'))
  assert.deepEqual(out,[])
  return {width:320,message:msg,destination:dest}
 }finally{await c.close()}
}
async function flow(page,w){
 const focusChecks={}
 for(const area of nav){
  const link=navElement(page,area)
  await link.focus()
  await page.keyboard.press('Enter')
  assert.equal(await link.getAttribute('aria-current'),'page')
  assert.equal(await page.locator('.pane:visible').count(),1)
  assert.ok(await one(page,area).isVisible())
  await page.locator('header a').first().focus()
  await page.keyboard.press('Shift+Tab')
  const wanted=await page.evaluate(()=>[...document.querySelectorAll('body *')].flatMap((e,i)=>e.matches('a[href],summary,select,input,button')&&!e.disabled&&e.tabIndex>=0&&e.getClientRects().length?[i]:[]))
  const actual=await keyboard(page)
  assert.deepEqual(actual.map(q=>q.index),wanted,'unreachable controls in '+area+' at '+w)
  const faults=actual.filter(x=>!x.centered||!x.visible||!x.focusVisible||!x.outline)
  assert.deepEqual(faults,[],'invisible focus in '+area+' at '+w+' '+JSON.stringify(faults))
  focusChecks[area]=actual.length
 }
 await page.goBack()
 assert.ok(await one(page,'scans').isVisible())
 await page.goForward()
 assert.ok(await one(page,'creative').isVisible())
 await show(page,'compare')
 const activate=async(id,key)=>{await one(page,id).press(key)}
 await activate('onTarget','Space')
 assert.ok(await one(page,'onTarget').isChecked())
 await activate('study','End')
 assert.equal(await one(page,'study').inputValue(),'240')
 const values=async()=>Promise.all(['one','two'].map(k=>one(page,k).inputValue()))
 const left=await values()
 await activate('one','ArrowDown')
 assert.deepEqual(await values(),left.slice().reverse())
 await activate('two','ArrowDown')
 assert.deepEqual(await values(),left)
 const at=async k=>{
  assert.equal(await one(page,'date').inputValue(),String(k))
  assert.equal(await one(page,'month').inputValue(),String(k))
  assert.equal(await one(page,'prev').isDisabled(),k===0)
  assert.equal(await one(page,'next').isDisabled(),k===77)
  assert.ok((await one(page,'month').getAttribute('aria-valuetext')).startsWith(await page.locator('#date option:checked').textContent()))
 }
 await activate('month','Home');await at(0)
 await activate('month','ArrowRight');await at(1)
 await activate('next','Enter');await at(2)
 await activate('prev','Space');await at(1)
 await activate('date','End');await at(77)
 await activate('date','ArrowUp');await at(76)
 await activate('month','End');await at(77)
 await page.locator('.notes summary').press('Space')
 assert.ok(await one(page,'annual').isVisible())
 await page.locator('.notes summary').press('Enter')
 assert.ok(!await one(page,'annual').isVisible())
 await page.locator('header a[href="#sources"]').press('Enter')
 assert.equal(new URL(page.url()).hash,'#sources')
 await page.locator('footer summary').press('Enter')
 assert.ok(await page.locator('footer pre').isVisible())
 await page.locator('footer summary').press('Space')
 // The first path is the goal line. Its coordinates give the physical targets.
 await one(page,'paths').scrollIntoViewIfNeeded()
 const points=await page.evaluate(()=>{
  const e=document.getElementById('paths'),box=e.getBoundingClientRect()
  const path=e.querySelector('path[fill="none"]').getAttribute('d')
  return path.slice(1).split(' L').slice(1).map(v=>[box.left+Number(v.split(' ')[0]),box.top+box.height/2])
 })
 assert.equal(points.length,78)
 for(const k of [0,11,36,76,77]){
  const [x,y]=points[k]
  if(w<530)await page.touchscreen.tap(x,y)
  else await page.mouse.move(x,y)
  await at(k)
 }
 await show(page,'target')
 for(const id of ['capital','protected','private']){
  await activate(id,'Home')
  const first=await one(page,id).inputValue()
  await activate(id,'End')
  assert.notEqual(await one(page,id).inputValue(),first)
 }
 await show(page,'creative');await activate('scenario','End')
 assert.equal(await one(page,'scenario').inputValue(),'fresh_2021')
 assert.match(await one(page,'hPeriod').innerText(),/^6 spending months/)
 await show(page,'compare')
 assert.equal(await one(page,'study').inputValue(),'240')
 await at(77)
 return {width:w,tabStops:focusChecks,touchSamples:w<530?5:0,pointerSamples:w>=530?5:0,history:true,disabledStates:true,swapBoth:true}
}
function probeDOM(){
 const visible=e=>e.getClientRects().length>0&&getComputedStyle(e).visibility!=='hidden'
 const rgb=css=>css.match(/[\d.]+/g).map(Number)
 const lum=([r,g,b])=>[r,g,b].map(x=>x/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4).reduce((a,b,i)=>a+b*[.2126,.7152,.0722][i],0)
 const contrast=(x,y)=>(Math.max(lum(x),lum(y))+.05)/(Math.min(lum(x),lum(y))+.05)
 const pairs=[],issues=[],bad=[]
 const all=[...document.querySelectorAll('body *')].filter(visible)
 for(const e of all){
  if(!e.matches('select')&&![...e.childNodes].some(n=>n.nodeType===3&&n.nodeValue.trim()))continue
  if(e.matches('option,noscript,script,style,.sr,:disabled'))continue
  let backgrounds=[],element=e
  if(e.closest('.funnel>div'))backgrounds.push([32,65,58])
  while(element){
   const s=getComputedStyle(element)
   if(s.backgroundImage.includes('gradient')){
    for(const m of s.backgroundImage.matchAll(/rgba?\([^)]+\)/g))backgrounds.push(rgb(m[0]))
   }
   const color=rgb(s.backgroundColor)
   if(color[3]!==0){backgrounds.push(color);break}
   element=element.parentElement
  }
  const style=getComputedStyle(e)
  const fg=rgb(e.matches('svg text')?style.fill:style.color)
  for(const bg of backgrounds){
   const ratio=contrast(fg,bg)
   if(ratio<4.5)bad.push([e.id||e.tagName,ratio.toFixed(3)])
   pairs.push(ratio)
  }
  if(e.matches('td,b,dd,.num,.huge')&&/[\$%]/.test(e.innerText)&&!e.innerText.includes(' ')){
   const range=document.createRange();range.selectNodeContents(e)
   if(range.getClientRects().length>1)issues.push('split amount '+e.innerText)
  }
 }
 const stamp=[...document.querySelectorAll('.stamp')].filter(visible)
 if(stamp.length!==1||!/offline.*29 dec 2026/i.test(stamp[0]?.textContent||''))issues.push('snapshot date')
 const chart=document.getElementById('paths')
 if(visible(chart)){
  const labels=[...chart.querySelectorAll('text')].map(q=>q.getBoundingClientRect())
  for(const [i,x] of labels.entries()){
   if(x.left<0||x.right>innerWidth)issues.push('axis clipping')
   for(const y of labels.slice(i+1))
    if(x.left<y.right-1&&x.right>y.left+1&&x.bottom>y.top+1&&x.top<y.bottom-1)issues.push('axis collision')
  }
  if(chart.getAttribute('aria-describedby')!=='description')issues.push('accessible caption')
 }
 return {issues,bad,count:pairs.length,min:Math.min(...pairs)}
}
async function layouts(page){
 const widths=[320,339,350,354,355,360,365,366,375,390,412,415,416,480,535,600,650,651,719,720,721,768,800,801,850,900,969,970,971,1024,1152,1260,1366,1440,1680,1920]
 const seen=[],errors=[]
 let foreground=0,minimum=100
 await page.locator('.notes summary').click()
 await page.locator('footer summary').click()
 for(const width of widths){
  await page.setViewportSize({width,height:width<650?740:860})
  for(const view of [...nav,'long','peak']){
   const area=['long','peak'].includes(view)?'compare':view
   await show(page,area)
   if(area==='compare')await page.evaluate(mode=>{
    const set=(id,value)=>{const e=document.getElementById(id);e.value=value;e.dispatchEvent(new Event('change',{bubbles:true}))}
    set('study',mode==='peak'?'257':mode==='long'?'266':'254')
    if(mode==='peak'){set('one',document.querySelector('#one').options[3].value);set('two','cash')}
    if(mode==='long'){set('one',document.querySelector('#one').options[6].value);set('two','cash')}
    const goal=document.getElementById('onTarget')
    if(goal.checked!==(mode!=='compare'))goal.click()
   },view)
   if(area==='markets')await page.evaluate(()=>document.querySelector('[data-market="7"]').click())
   if(area==='creative')await page.evaluate(()=>{const e=document.getElementById('scenario');e.value='fresh_2021';e.dispatchEvent(new Event('change',{bubbles:true}))})
   const m=await measures(page),k=await page.evaluate(probeDOM)
   const problems=[...m.issues,...k.issues,...k.bad]
   if(problems.length)errors.push([width,view,problems])
   foreground+=k.count;minimum=Math.min(minimum,k.min)
   seen.push([width,view])
  }
 }
 return {widths,statesPerWidth:7,total:seen.length,textColorPairs:foreground,minimumContrast:Number(minimum.toFixed(3)),errors}
}
async function pixels(page,kind,selector,save){
 const locator=page.locator(selector)
 await locator.scrollIntoViewIfNeeded()
 const a=await locator.screenshot({animations:'disabled',scale:'css'})
 if(save&&record&&!fs.existsSync(picture(kind)))fs.writeFileSync(picture(kind),a,{flag:'wx'})
 const values=await page.evaluate(async data=>{
  const blob=new Blob([Uint8Array.from(atob(data),c=>c.charCodeAt(0))],{type:'image/png'})
  const image=await createImageBitmap(blob),cc=new OffscreenCanvas(image.width,image.height)
  const c=cc.getContext('2d');c.drawImage(image,0,0)
  const bytes=c.getImageData(0,0,image.width,image.height).data,counts={}
  for(let i=0;i<bytes.length;i+=4){
   const h=Array.from(bytes.slice(i,i+3),n=>n.toString(16).padStart(2,'0')).join('')
   counts[h]=(counts[h]||0)+1
  }
  return Object.fromEntries(['91f3c9','a0bcff','ffd48c','20413a'].map(k=>[k,counts[k]||0]))
 },a.toString('base64'))
 return values
}
async function forced(page){
 await page.emulateMedia({forcedColors:'active'})
 await one(page,'onTarget').check()
 const plot=await pixels(page,'forced-chart','#paths',true)
 await show(page,'target')
 await page.selectOption('#protected',{index:1})
 const bar=await pixels(page,'forced-bar','.bar',true)
 await show(page,'scans')
 const funnel=await pixels(page,'forced-funnel','.funnel',true)
 await show(page,'markets')
 const indicators=await page.evaluate(()=>['#pages [aria-current]','#marketPick [aria-pressed=true]'].map(sel=>{
  const style=getComputedStyle(document.querySelector(sel))
  return style.outlineStyle!=='none'&&parseFloat(style.outlineWidth)>0
 }))
 const visible=[plot,bar].every(x=>['91f3c9','a0bcff','ffd48c'].every(k=>x[k]>20))&&funnel['20413a']>500&&indicators.every(Boolean)
 return {plot,bar,funnel,indicators,visible}
}
withBrowser(async b=>{
 brief.browser=b.version()
 brief.package=integrity()
 const views=async p=>{
  const list=await links(p,test),destinations=Object.fromEntries(list.filter(x=>!x.hash).map(x=>[x.path,x.sha256]))
  assert.equal(Object.keys(destinations).length,brief.package.distinctFiles)
  assert.equal(list.length+1,brief.package.linksIncludingNoscript)
  return {linksInDOM:list.length,destinations,checks:await evidence(p)}
 }
 const results=await Promise.all([
  local(b,test,1280,860,views),local(b,test,1160,768,forced),fallback(b),
  ...(initial?[]:[local(b,test,320,720,p=>flow(p,320)),local(b,test,1366,860,p=>flow(p,1366)),local(b,test,1440,900,layouts)])
 ])
 ;[brief.review,brief.forced,brief.scriptDisabled,brief.mobile,brief.desktop,brief.layouts]=results
 brief.ok=!brief.review.checks.issues.length&&brief.forced.visible&&brief.layouts?.errors.length===0
 brief.outsideRequests=0;brief.executionErrors=0
 if(!initial) {
  if(!brief.ok)console.error(JSON.stringify({issues:brief.review.checks.issues,forced:brief.forced,errors:brief.layouts?.errors.slice(0,15)}))
  assert.ok(brief.ok)
 }else assert.equal(brief.ok,false)
 write()
 console.log(JSON.stringify({sha256:pin,passed:brief.ok,links:brief.review.linksInDOM,forced:brief.forced.visible,views:brief.layouts?.total,contrast:brief.layouts?.minimumContrast,issues:brief.review.checks.issues}))
}).catch(e=>{console.error(e);process.exitCode=1})

