'use strict'
const {local,withBrowser,links,assert,measures,pageOf,view,fs,path}=require('../../explore/qa.cjs')
const {createHash}=require('node:crypto')
const [pin,state]=process.argv.slice(2)
const test=pageOf(__dirname,'Roadmap',pin,state==='installed')
const manifest=JSON.parse(fs.readFileSync(test.p,'utf8').split('const model=')[1].split(';\nconst get=')[0])
const widths=[1280,390,320,360,414,499,642,735,736,800,900,901,1075,1512]
const full=async p=>{
 const m=await measures(p)
 assert.deepEqual(m.issues,[])
 assert(m.hot.every(x=>x[2]>=35))
 assert(!/undefined|@@|NaN|Infinity/.test(await p.innerText('body')))
 await links(p,test)
}
withBrowser(async b=>{
 let coverage=0
 for(const w of widths)await local(b,test,w,w>900?1024:890,async p=>{
  const nav=p.locator('nav button')
  assert.equal(await nav.count(),6)
  assert.equal(await p.locator('#pct').innerText(),(manifest.steps[0].gone*25)+'%')
  assert.equal(await p.locator('nav .mini').count(),5)
  assert.equal(await p.locator('#asof').textContent(),manifest.asof)
  assert.equal(await p.locator('#references a').count(),2)
  if(!state&&[1280,390,320].includes(w))await view(p,test,w)
  for(const [i,s]of manifest.steps.entries()){
    const button=nav.nth(i)
    if(i===1){await button.focus();await p.keyboard.press('Enter')}else await button.click()
    await full(p)
    assert.equal(await button.getAttribute('aria-current'),'step')
    assert.equal(await p.locator('#headline').innerText(),s.title)
    assert.equal(await p.locator('#jobs li').count(),s.todo.length)
    assert.equal(await p.locator('#jobs .done').count(),i===0?s.gone:0)
    assert.equal(await p.locator('#track').isVisible(),!!s.n)
    if(s.n)assert.equal(await p.locator('#bar').evaluate(el=>el.value),100*s.gone/s.n)
    assert.equal(await p.locator('#next').textContent(),s.next)
    assert.equal(await p.locator('#observed').textContent(),s.observation)
    assert.equal(await p.locator('#statusnote').isVisible(),true)
    if(s.n)assert.equal(await button.locator('.mini span').evaluate(el=>el.style.width),(100*s.gone/s.n)+'%')
    assert((await p.locator('#owner').textContent()).endsWith(s.who))
    const info=p.locator('#example')
    assert.equal(await info.isVisible(),i===0||i===2)
    if(i===0||i===2){
     const summary=info.locator('summary')
     if(i===0){await summary.focus();await p.keyboard.press('Enter')}else await summary.click()
     assert(await info.evaluate(q=>q.open))
     await full(p)
     if(i===0&&[390,1280].includes(w)){
      for(const v of manifest.sizes){
       for(const [k,r]of [['capital','capital_cents'],['tier','tier_bps'],['bytes','size'],['bridge','bridge']])await p.locator('#'+k).selectOption(String(v[r]))
       for(const [k,m]of [['principal',v.principal],['need',v.recover]])assert.equal(await p.locator('#'+k).textContent(),(m/1000000).toFixed(6))
       assert.equal(await p.locator('#nominal').textContent(),v.plan_cents+'¢')
       assert.equal(await p.locator('#deposit').textContent(),'≈ '+(Number(v.deposit)*100).toFixed(2)+'¢')
       const why=await p.locator('#meaning').textContent()
       assert(v.possible?why.includes((v.required/1e6).toFixed(6)):why.includes('cannot qualify'))
      }
      if(!state)await info.screenshot({path:path.join(__dirname,'Case-'+pin.slice(0,10)+'-'+w+'.png')})
     }
     await summary.click()
     assert(!(await info.evaluate(q=>q.open)))
    }
    coverage++
  }
  for(let j=0;j<7;j++){await p.locator('#go').click();assert.equal(await p.locator('#headline').innerText(),manifest.steps[j%6].title)}
 })
 const reader=createHash('sha256').update(fs.readFileSync(__filename)).digest('hex')
 const name=path.join(__dirname,'QA-'+pin.slice(0,12)+'-'+(state?'installed':'draft')+'.json')
 const rec=JSON.stringify({reader,pin,widths,coverage},null,2)+'\n'
 if(!fs.existsSync(name))fs.writeFileSync(name,rec,{flag:'wx'})
 assert.equal(fs.readFileSync(name,'utf8'),rec)
 console.log('6 steps at 14 widths, links, keyboard, progress, next and return',coverage,pin)
}).catch(e=>{console.error(e);process.exitCode=1})
