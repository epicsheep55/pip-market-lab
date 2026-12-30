const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto')
const {pathToFileURL}=require('node:url')
const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const dest=path.resolve(__dirname,'../../../outputs/Pip-Day')
const state=process.argv[2], digest=process.argv[3]
assert(['stage','live'].includes(state))
const root=state==='stage'?path.join(__dirname,'compact'):dest
const hash=data=>crypto.createHash('sha256').update(data).digest('hex')
const filename=path.join(root,'Brief-28.html')
const url=pathToFileURL(filename).href
assert.equal(hash(fs.readFileSync(filename)),digest)
const result={page:digest,stage:state,widths:0,keys:0,links:0,requests:0,shots:{}}
const report=path.join(__dirname,'Display-'+state+'.json')
withBrowser(async b=>{
 const errors=[]
 for(const w of [1440,1156,998,800,751,750,618,520,430,390,375,350,320,280]){
 const ctx=await b.newContext({viewport:{width:w,height:w<=430?844:970},serviceWorkers:'block',reducedMotion:'reduce'})
 const page=await ctx.newPage()
 page.on('pageerror',()=>errors.push('page'))
 page.on('request',r=>{if(r.url()!==url)result.requests++})
 await page.route(/^https?:/,r=>r.abort())
 await page.goto(url);await page.evaluate(()=>document.fonts.ready)
 const check=async()=>{
  const d=await page.evaluate(()=>({ok:document.documentElement.scrollWidth<=innerWidth+1,headline:document.querySelector('h1').textContent,stats:[...document.querySelectorAll('dd')].map(x=>x.textContent),fits:[...document.querySelectorAll('dt,dd,p,summary,h2,.statrow,.line,nav')].every(e=>e.clientWidth===0||e.scrollWidth<=e.clientWidth+2),labels:[...document.querySelectorAll('a')].map(a=>a.getAttribute('href')),c:[...document.querySelectorAll('.statrow strong')].map(v=>v.textContent),private:!!document.querySelector('script,iframe,input,form,object,video,button')}))
  assert(d.ok&&d.fits&&!d.private,'layout '+w)
  assert.equal(d.headline,'All 10 approvals stopped before signing.')
  assert.deepEqual(d.stats,['3,924','125','43','10'])
  assert.deepEqual(d.c,['5 of 9','1 of 9','0 of 9'])
  assert.equal(d.labels.length,5)
  for(const h of d.labels){assert(!h.includes(':')&&fs.statSync(path.resolve(dest,h)).isFile());result.links++}
 }
 await check()
 if([1440,390,320].includes(w)){
  const pic=await page.screenshot({path:path.join(__dirname,'compact-'+state+'-'+w+'.png'),fullPage:true,animations:'disabled'})
  result.shots[w]=hash(pic)
 }
 for(let i=0;i<2;i++){
   await page.keyboard.press('Tab')
   assert(await page.evaluate(()=>document.activeElement.tagName==='SUMMARY'))
   await page.keyboard.press('Enter')
   assert(await page.locator('details').nth(i).evaluate(n=>n.open))
   result.keys+=2;await check()
 }
 for(let n=0;n<5;n++){
   await page.keyboard.press('Tab');assert(await page.evaluate(()=>document.activeElement.tagName==='A'));result.keys++
 }
 await ctx.close()
 result.widths++
 }
 assert.equal(result.requests,0);assert.equal(errors.length,0)
 const json=JSON.stringify(result,null,2)+'\n'
 if(fs.existsSync(report))assert.deepEqual(JSON.parse(fs.readFileSync(report)),result)
 else fs.writeFileSync(report,json,{flag:'wx'})
 console.log(result.widths,result.keys,result.links,result.requests,hash(json))
}).catch(e=>{console.error(e.message);process.exitCode=1})
