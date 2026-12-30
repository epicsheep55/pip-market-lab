"use strict"
const {local,withBrowser,links,assert,measures,pageOf,view}=require('../explore/qa.cjs')
const [pin,state]=process.argv.slice(2)
const test=pageOf(__dirname,'IncomeCheck',pin,state==='installed')
const widths=[1300,390,320,355,380,483,635,684,796,846,902,996,1030,1152]
withBrowser(async browser=>{
 for(const w of widths){
  await local(browser,test,w,w===1300?1100:908,async p=>{
   const refs=await links(p,test)
   const measure=async()=>{
    const chk=await measures(p)
    assert.deepEqual(chk.issues,[],String(w)+' '+JSON.stringify(chk.issues))
    assert(!/NaN|Infinity|undefined|@@/.test(await p.innerText('body')))
   }
   await measure()
   if(!state&&[1300,390,320,846].includes(w))await view(p,test,w)
   assert.equal(await p.textContent('#swing'),'+$58,906')
   assert.equal(await p.textContent('#spent'),'$192,000')
   assert.equal(await p.textContent('#balance'),'$225,213')
   assert((await p.textContent('#split')).includes('$3,534.39'))
   assert((await p.textContent('#split')).includes('$221,678.73'))
   await p.focus('#tile button[aria-pressed=true]')
   await p.keyboard.press('ArrowUp')
   assert.equal(await p.textContent('#focus'),'Dec 2024')
   await p.keyboard.press('Home')
   assert.equal(await p.textContent('#focus'),'Jan 2022')
   await p.locator('#tests button').nth(1).click()
   assert.equal(await p.textContent('#balance'),'$17,265')
   assert.equal(await p.textContent('#swing'),'−$102,258')
   assert.equal(await p.textContent('#bills'),'48 of 48 payments')
   await p.selectOption('#calendar','JJ')
   assert.equal(await p.textContent('#bills'),'34 of 48 payments')
   await p.selectOption('#term','2021-2025')
   await p.selectOption('#cost','high')
   await p.selectOption('#roster','AMD')
   await measure()
   await p.locator('#reset').click()
   await p.selectOption('#calendar','DJ')
   assert.equal(await p.textContent('#balance'),'$106,408')
   await p.selectOption('#term','2021-2024')
   assert.equal(await p.inputValue('#calendar'),'DD')
   await measure()
   const checks=await p.evaluate(full=>{
     const problems=[]
     const keys=Object.keys(dataset.r)
     let seen=0
     for(const k of keys){
      jump(k)
      const r=dataset.r[k]
      if(selection!==k||id('bills').textContent!==r.count+' of '+r.n+' payments'||id('balance').textContent!==usd(r.end))problems.push(k+' result')
      if(id('tile').querySelectorAll('button.no').length!==r.n-r.count)problems.push(k+' failed')
      if(id('status').classList.contains('warn')===r.ok)problems.push(k+' warning')
      if(r.pending&&!id('split').textContent.includes(usd(r.pending,2)))problems.push(k+' pending')
      if(r.first&&id('split').textContent.includes('after the bill'))problems.push(k+' deadline')
      if(full){
       for(let m=1;m<=r.n;m++){
        inspect(m)
        seen++
        const x=dataset.s[k.slice(0,-5)][r.start+m-1]
        if(id('monthend').textContent!==usd(x[1])||id('cash').textContent!==usd(x[3])||id('focus').textContent!==stamp(x[0]))problems.push([k,m])
       }
      }
     }
     return {problems,seen,n:keys.length}
   },[1300,320].includes(w))
   assert.equal(checks.n,32)
   assert.equal(checks.seen,[1300,320].includes(w)?1632:0)
   assert.deepEqual(checks.problems,[])
   await measure()
   console.log(w,refs.length,checks.n,checks.seen)
  })
 }
}).catch(e=>{console.error(e.stack);process.exitCode=1})
