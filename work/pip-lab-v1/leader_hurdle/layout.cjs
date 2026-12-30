"use strict"
const {target,withBrowser,local,measures,assert,path,fs}=require("../teams/profit_review/browser.cjs")
const report=target("work/pip-lab-v1/teams/published_leaders/Leaders.html","04fe61a63f585b4ef9149c4d3a7b1ff16d0f47463f00086a7ab87e6225aa32ec")
const sizes=[1280,390,320,342,365,418,520,615,785,910,1030]
withBrowser(async b=>{
 for(const w of sizes)await local(b,report,w,940,async page=>{
  const get=async k=>{
   const n=await page.locator(".v"+k+":visible").count()
   assert(n>0)
   assert.equal(await page.locator(".v"+(k==="standard"?"higher":"standard")+":visible").count(),0)
   const a=await measures(page)
   assert.deepEqual(a.issues,[],"Width "+w+", "+JSON.stringify(a.issues))
   const t=await page.innerText("body")
   assert(!/\bNaN|undefined|\bInfinity/.test(t))
   return t
  }
  const s=await get('standard')
  if([390,1280].includes(w)){
   const p=path.join(__dirname,"Leaders-"+w+".png")
   if(!fs.existsSync(p))await page.screenshot({path:p})
  }
  await page.focus("#standard")
  await page.keyboard.press("ArrowRight")
  const h=await get("higher")
  assert.notEqual(h,s)
  await page.keyboard.press("ArrowLeft")
  assert.equal(await get("standard"),s)
  for(const k of ["standard","higher"]){
   await page.locator("label[for="+k+"]").click()
   const list=page.locator("details:visible summary")
   const count=await list.count()
   await page.locator("details:visible").evaluateAll(x=>x.forEach(e=>e.open=true))
   await get(k)
   assert(count>0)
   await page.locator("details:visible").evaluateAll(x=>x.forEach(e=>e.open=false))
   console.log(k,w,count)
  }
 })
}).catch(e=>{console.error(e.stack);process.exitCode=1})
