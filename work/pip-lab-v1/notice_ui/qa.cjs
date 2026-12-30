'use strict'
const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const {pathToFileURL}=require('node:url'),{createHash}=require('node:crypto')
const [hash,name,mode,where]=process.argv.slice(2)
const valid=['FirstChecks.html','EarlyChecks.html','MiddayChecks.html','TradeChecks.html']
assert(/^[a-f0-9]{64}$/.test(hash)&&valid.includes(name)&&['all','shots'].includes(mode)&&['stage','live'].includes(where))
const proof=path.join(__dirname,'preview-'+hash.slice(0,12))
const day=path.resolve(__dirname,'../../../outputs/Pip-Day')
const page=path.join(where==='live'?day:proof,name)
const checksum=p=>createHash('sha256').update(fs.readFileSync(p)).digest('hex')
assert.equal(checksum(page),hash)
const readFile=n=>JSON.parse(fs.readFileSync(path.join(proof,n+'.json'),'utf8'))
const links=readFile('Links'),evidence=readFile('Audit')
assert.equal(evidence.html_sha256,hash)
const route=pathToFileURL(page).href
const stats={hash,name,mode,where,network:0,widths:0,keys:0,links:0,figures:0,groups:0,zoom:0}
async function test(b,width){
 const ctx=await b.newContext({viewport:{width,height:width<540?844:930},deviceScaleFactor:1,javaScriptEnabled:false})
 const p=await ctx.newPage(),errors=[],request=[]
 p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,100))})
 p.on('pageerror',e=>errors.push(e.message))
 p.on('request',q=>request.push(q.url()))
 await p.route(/^https?:/,r=>{stats.network++;return r.abort()})
 await p.goto(route)
 await p.evaluate(()=>document.fonts.ready)
 assert.equal(await p.locator('script,form,button,iframe,object,video').count(),0)
 assert.equal(await p.locator('h1:visible').count(),1)
 const check=async()=>{
  const errors=await p.evaluate(()=>{
   let issues=[]
   if(document.documentElement.scrollWidth>innerWidth+1)issues.push('viewport')
   for(let el of document.querySelectorAll('main,.brand,nav a,h1,h2,h3,.counts,.rail,.cardhead,.card,.intro,.line,.nav,.deck,tbody td,tbody th,.ledger,details,summary,footer a,.step,.money,.graph,p,.numbers')){
    let r=el.getBoundingClientRect()
    if(!r.width)continue
    if((el.clientWidth>0&&el.scrollWidth>el.clientWidth+2)||r.left< -1||r.right>innerWidth+1)
      issues.push([el.tagName,el.className||el.getAttribute('data-col'),Math.round(r.right),el.scrollWidth-el.clientWidth])
   }
   for(const selector of ['nav a','.card','.step','tbody tr','[data-cost]','.line span:first-child','footer a']){
    const rects=[...document.querySelectorAll(selector)].map(el=>el.getBoundingClientRect())
    for(let i=0;i<rects.length;i++)for(let j=0;j<i;j++){
      let a=rects[i],z=rects[j]
      if(Math.min(z.right,a.right)>Math.max(z.left,a.left)+1&&Math.min(z.bottom,a.bottom)>Math.max(z.top,a.top)+1)issues.push([selector,i,j])
    }
   }
   return issues.slice(0,6)
  })
  assert.deepEqual(errors,[],JSON.stringify([width,errors]))
 }
 await check()
 assert.equal(await p.locator('tbody tr:visible').count(),Object.keys(evidence.groups).length+Object.keys(evidence.periods).length)
 assert.equal(await p.locator('[data-cost]:visible').count(),4)
 for(const [k,v] of Object.entries(evidence.cost_cents)){
  const el=p.locator('[data-cost="'+k+'"]')
  assert.equal(await el.innerText(),v)
  const ratio=await el.evaluate(s=>{
   const parent=s.closest('.cost'),strip=parent.querySelector('.bar')
   return strip.firstElementChild.getBoundingClientRect().width/strip.getBoundingClientRect().width
  })
  assert(Math.abs(Number(v)/14-ratio)<.002)
  stats.figures++
 }
 for(const [g,v] of Object.entries(evidence.groups)){
   const el=p.locator('[data-group="'+g+'"]')
   assert.equal(await el.locator('.numbers strong').innerText(),String(v.total))
   assert.equal(await el.locator('.numbers span').innerText(),(v.total===1?'approval':'approvals')+' · '+v.first+' first · '+v.repeat+' repeat')
   assert.deepEqual(await el.locator('.counts b').allTextContents(),[v.sol,v.old,v.unresolved+v.missing].map(String))
   assert.equal(await el.locator(".outcome").innerText(),v.sol+v.old>0?(v.sol+v.old)+" of "+v.total+" stopped before signing.":!v.total?"No approval to check in this period.":"The notices do not establish what happened.")
   const bars=await el.locator('.rail').evaluate(n=>[...n.children].map(child=>child.getBoundingClientRect().width/n.getBoundingClientRect().width))
   const wanted=[v.sol,v.old,v.unresolved+v.missing].filter(x=>x>0).map(q=>q/v.total)
   assert.equal(bars.length,wanted.length)
   wanted.forEach((q,j)=>assert(Math.abs(bars[j]-q)<.002))
   stats.groups++
 }
 const sources=await p.locator('a').evaluateAll(nodes=>nodes.map(el=>el.getAttribute('href')))
 assert.deepEqual(sources.filter(s=>s[0]!=='#').sort(),Object.keys(links).sort())
 for(const href of sources){
    if(href.startsWith('#'))assert.equal(await p.locator(href).count(),1)
    else assert.equal(checksum(path.resolve(day,href)),links[href])
    stats.links++
 }
 if(mode==='shots')await p.screenshot({path:path.join(proof,where+'-'+width+'.png'),fullPage:true})
 await p.keyboard.press('Tab')
 assert.equal(await p.locator('.skip:focus-visible').count(),1)
 await p.keyboard.press('Tab')
 assert.equal(await p.locator('nav a:focus-visible').count(),1)
 for(const j of [0,1]){
    const control=p.locator('summary').nth(j)
    await control.focus()
    await p.keyboard.press('Enter')
    assert.equal(await p.locator('details[open]').count(),1)
    await check()
    await p.keyboard.press('Space')
    assert.equal(await p.locator('details[open]').count(),0)
    stats.keys+=2
 }
 if(width===1440||width===975){
    await p.evaluate(()=>{document.body.style.zoom='200%'})
    await check()
    stats.zoom++
 }
 assert.deepEqual(errors,[])
 assert.deepEqual(request,[route])
 stats.widths++
 await ctx.close()
}
withBrowser(async b=>{
 const sizes=mode==='all'?[1440,1280,1140,1024,981,976,975,961,900,841,812,811,810,780,672,610,541,540,440,390,375,360,340,320,280]:[1440,390,320]
 for(let w of sizes)await test(b,w)
 const bytes=JSON.stringify(stats)+'\n'
 const dst=path.join(proof,mode+'-'+where+'.json')
 if(!fs.existsSync(dst))fs.writeFileSync(dst,bytes,{flag:'wx'})
 assert.equal(fs.readFileSync(dst,'utf8'),bytes)
 console.log(bytes.trim())
}).catch(e=>{console.error(String(e.stack).slice(0,1100));process.exitCode=1})
