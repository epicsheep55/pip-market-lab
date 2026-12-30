"use strict"
const {path,local,withBrowser,links,assert,fs,digest,measures,pageOf,view}=require('../explore/qa.cjs')
const [pin,installed]=process.argv.slice(2)
const t=pageOf(__dirname,'Companies',pin,installed==='installed')
withBrowser(async browser=>{
for(const w of [1300,390,320,375,425,548,569,750,770,885,986,1060]){
 await local(browser,t,w,w===1300?1015:890,async p=>{
  async function shape(){
   const v=await measures(p)
   if(v.issues.length)console.log(w,v.issues.slice(0,3))
   assert.equal(v.issues.length,0)
  }
  const l=await links(p,t)
  const txt=async (s,z)=>assert.equal(await p.innerText('#'+s),z)
  await shape()
  await txt('ending','$1,119,402')
  await txt('passed','0 of 115')
  await txt('without','$80,602')
  if(!installed&&[1300,390].includes(w))await view(p,t,w)
  await p.click('#before');await p.focus('#cursor')
  await p.keyboard.press('ArrowRight')
  assert.equal(await p.inputValue('#cursor'),'120')
  await p.click('#scale');await p.click('#months16')
  await txt('passed','1 of 111')
  await p.click('#highest');assert.equal(await p.inputValue('#date'),'110')
  assert((await p.innerText('#trial')).includes('$105,964.13'))
  await p.focus('#months16')
  if(!installed&&[1300,390].includes(w)){
    await p.locator('#starts').evaluate(x=>x.scrollIntoView({block:'start'}))
    await view(p,t,w,'-trial')
  }
  await p.selectOption('#method','named')
  await txt('passed','16 of 111')
  await p.selectOption('#friction','stress')
  await p.click('#months12');await p.click('#lowest')
  await p.click('main details summary')
  await shape()
  await p.selectOption('#method','cash');await txt('ending','$40,000');await txt('fees','$0.00')
  await p.selectOption('#method','drift_no_best')
  await p.click('#last')
  await p.click('#months16');await txt('passed','0 of 111')
  await p.selectOption('#omit','1')
  await shape()
  console.log(w,l.length)
 })
}
}).catch(e=>{console.error(e.stack);process.exitCode=1})
