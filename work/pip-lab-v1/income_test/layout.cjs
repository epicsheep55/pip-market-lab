"use strict"
const {path,target,local,withBrowser,assert,fs}=require('../teams/profit_review/browser.cjs')
const [place,pin]=process.argv.slice(2)
const test=target(place,pin)
withBrowser(async browser=>{
for(const [w,h]of [[1260,880],[390,982],[310,710],[600,926],[978,900]]){
 await local(browser,test,w,h,async p=>{
   const out=await p.evaluate(()=>[document.body.scrollWidth,document.body.dataset.selection,document.getElementById('average').textContent])
   console.log(w,out)
   assert(out[0]<=w);assert.equal(out[2],'+$50.11')
   if([390,1260].includes(w)){
    const f=path.join(__dirname,'View-'+pin.slice(0,9)+'-'+w+'.png')
    if(!fs.existsSync(f))await p.screenshot({path:f})
   }
   await p.selectOption('#span','sixteen')
   await p.selectOption('#slots','3')
   await p.selectOption('#bp','40')
   await p.selectOption('#mode','pay')
   await p.focus('#bars button')
   await p.keyboard.press('End')
   assert.equal(await p.locator('#bars button[aria-pressed=true]').count(),1)
   assert((await p.locator('#month').innerText()).includes('Nov 2026'))
   await p.evaluate(()=>{for(const d of document.querySelectorAll('details'))d.open=true})
   assert((await p.evaluate(()=>document.body.scrollWidth))<=w)
 })
}
}).catch(e=>{console.error(e);process.exitCode=1})
