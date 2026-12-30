"use strict"
const {path,local,withBrowser,links,assert,fs,digest,measures,pageOf,view}=require('../explore/qa.cjs')
const [pin,installed]=process.argv.slice(2)
const test=pageOf(__dirname,'Trials',pin,installed==='installed')
const cases=JSON.parse(fs.readFileSync(path.join(__dirname,'Cases.json'),'utf8')).grid
withBrowser(async browser=>{
 for(const w of [1260,390,320,600,795,960,1024]){
 await local(browser,test,w,w===1260?910:854,async p=>{
  const checked=await links(p,test)
  assert(checked.length>=7)
  if(!installed&&[1260,390].includes(w))await view(p,test,w)
  await p.focus('#matrix button[aria-pressed=true]')
  await p.keyboard.press('End');await p.keyboard.press('Enter')
  assert.equal(await p.inputValue('#size'),'20000')
  await p.keyboard.press('Home');await p.keyboard.press('ArrowRight')
  await p.keyboard.press('ArrowDown');await p.keyboard.press('Space')
  assert.equal(await p.inputValue('#size'),'2000')
  assert.equal(await p.inputValue('#rate'),'10')
  await p.click('#reset')
  assert.equal(await p.locator('#lower').innerText(),'−$1,110.91')
  await p.click('#thin');assert.equal(await p.locator('#lower').innerText(),'$4,043.63')
  assert(await p.locator('#knife').isVisible())
  await p.click('#doubt');assert.equal(await p.locator('#lower').innerText(),'$3,023.03')
  assert(!(await p.locator('#knife').isVisible()))
  const all=await p.evaluate(()=>{
   const result=[]
   for(const m of ['persistent','short','full','nonpayer']){
    const sel=document.querySelector('#mode');sel.value=m;sel.dispatchEvent(new Event('change'))
    for(const b of document.querySelectorAll('#matrix button')){
     b.click()
     result.push([document.body.dataset.selection,...['trials','point','lower','fee'].map(k=>document.getElementById(k).textContent),document.querySelectorAll('#matrix button[aria-pressed=true]').length])
    }
   }
   for(const s of document.querySelectorAll('details'))s.open=true
   return result
  })
  assert.equal(all.length,120)
  for(const [i,t] of cases.entries()){
   const dollars=v=>(v<0?'−':'')+'$'+Math.abs(v).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2})
   assert.deepEqual(all[i],[[t.mode,t.per_side,t.treatment_pct].join('-'),t.trials_month.toLocaleString('en-US'),dollars(t.point.net),dollars(t.conservative.net),dollars(t.need_fee),1])
  }
  const u=await measures(p)
  console.log(w,u.issues,all.length);assert.deepEqual(u.issues,[])
  assert.equal(await p.evaluate(()=>document.body.scrollWidth),w)
 })
 }
}).catch(e=>{console.error(e);process.exitCode=1})
