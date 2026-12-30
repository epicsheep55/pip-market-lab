"use strict"
const {path,local,withBrowser,links,assert,fs,digest,measures,pageOf,view}=require('../explore/qa.cjs')
const [pin,installed]=process.argv.slice(2)
const test=pageOf(__dirname,'IncomePaths',pin,installed==='installed')
const sample=JSON.parse(fs.readFileSync(path.join(__dirname,'Summary.json'),'utf8')).grid
withBrowser(async browser=>{
for(const w of [1260,390,320,375,440,600,790,840,980,1024]){
 await local(browser,test,w,w===1260?954:900,async p=>{
 const x=await links(p,test)
 if(!installed&&[1260,390].includes(w))await view(p,test,w)
 async function shape(){
  const t=await measures(p)
  if(t.issues.length)console.log(w,t.issues.slice(0,4))
  assert.equal(t.issues.length,0)
 }
 await shape()
 assert.equal(await p.innerText('#support'),'$1,420.82')
 assert.equal(await p.innerText('#short'),'$2,579.18')
 await p.click('[data-income="2000"]');assert.equal(await p.innerText('#passed'),'23 of 72')
 await p.click('#lump');assert.equal(await p.innerText('#support'),'$372.26')
 await p.click('#hard');assert.equal(await p.innerText('#support'),'$521.29')
 await p.click('#longer');assert.equal(await p.innerText('#support'),'$2,349.64')
 await p.focus('#map button[aria-pressed=true]');await p.keyboard.press('End');await p.keyboard.press('Enter')
 assert.equal(await p.inputValue('#years'),'30')
 await p.keyboard.press('Home');await p.keyboard.press('Space')
 assert.equal(await p.inputValue('#years'),'5')
 await p.selectOption('#method','Cash')
 assert.equal(await p.innerText('#short'),'Floor failed')
 await shape()
 await p.selectOption('#method','Equity')
 await p.selectOption('#window','separate')
 await p.selectOption('#spend','20')
 await p.selectOption('#limit','0')
 await p.click('button[data-x="2000"][data-y="30"]')
 await p.evaluate(()=>{for(const b of document.querySelectorAll('details'))b.open=true})
 if(!installed&&[1260,390].includes(w)){
  await p.locator('#grid').scrollIntoViewIfNeeded()
  await view(p,test,w,'-grid')
 }
 await shape()
 let checks=0
 if(w===1260){
  const arr=await p.evaluate(()=>{
   const out=[]
   for(const [tag,a]of historyRows){
    const [method,cost,path,years,spend,saving,windowPeriod]=tag.split('|')
    const controls={method,cost,path,years,spend,saving,window:windowPeriod}
    for(const [k,x]of Object.entries(controls))get(k).value=x
    const u=line(years,saving)
    if(u.key!==tag)throw Error('series')
    for(let v=0;v<3;v++){
     get('limit').value=v
     const t=line(years,saving)
     out.push(t.main.join(','))
    }
   }
   return out
  })
  const truth=Object.keys(sample).sort().flatMap(k=>Object.keys(sample[k]).sort().flatMap(f=>['exhaustion','contributions','both'].map(name=>{
   const t=sample[k][f][name];return [...t.q,t.nulls,...t.full,...t.minmax].join(',')
  })))
  assert.deepEqual(arr,truth);checks=arr.length
 }
 console.log(w,x.length,checks)
 })
}
}).catch(e=>{console.error(e);process.exitCode=1})
