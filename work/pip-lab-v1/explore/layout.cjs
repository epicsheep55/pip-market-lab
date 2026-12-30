"use strict"
const {path,local,withBrowser,links,assert,fs,digest,measures,pageOf,view}=require('./qa.cjs')
const [pin,installed]=process.argv.slice(2)
const test=pageOf(__dirname,'Explore',pin,installed==='installed')
const shots=[1260,390]
const panel=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../teams/chart_data/Panel.json'),'utf8')).studies
withBrowser(async browser=>{
for(const w of [1260,390,320,600,768,830,1100]){
 await local(browser,test,w,w===1260?927:876,async p=>{
 const x=await links(p,test);assert(x.length>36)
 if(!installed&&shots.includes(w))await view(p,test,w)
 async function shape(){
  const t=await measures(p)
  if(t.issues.length)console.log(w,t.issues.slice(0,4))
  assert.equal(t.issues.length,0)
 }
 await shape()
 assert.equal(await p.innerText('#edge'),'+$0.44')
 await p.focus('#month');await p.keyboard.press('Home')
 assert.equal(await p.inputValue('#date'),'0')
 await p.keyboard.press('ArrowRight')
 assert.equal(await p.inputValue('#date'),'1')
 await p.click('#onTarget')
 await p.selectOption('#study','257')
 await p.selectOption('#two','wide')
 assert.equal(await p.inputValue('#one'),'eight')
 await p.click('#pages a[href="#target"]')
 await shape()
 if(!installed&&shots.includes(w))await view(p,test,w,'-goal')
 assert.equal(await p.innerText('#liquid'),'144.44%')
 await p.selectOption('#capital','400000')
 assert.equal(await p.innerText('#yearRate'),'12%')
 await p.click('#pages a[href="#markets"]')
 await p.click('button[data-market="7"]');await shape()
 if(!installed&&shots.includes(w))await view(p,test,w,'-markets')
 await p.click('#pages a[href="#scans"]')
 await shape()
 if(!installed&&shots.includes(w))await view(p,test,w,'-scanner')
 await p.click('#pages a[href="#creative"]')
 await shape()
 assert.equal(await p.innerText('#hAvg'),'$4,165.70')
 await p.selectOption('#scenario','cash_rolling')
 assert.equal(await p.innerText('#hAvg'),'$2,956.35')
 if(!installed&&shots.includes(w))await view(p,test,w,'-income')
 await p.click('#pages a[href="#compare"]')
 await p.locator('details').first().evaluate(a=>a.open=true)
 await p.click('#onTarget')
 const results=await p.evaluate(()=>{
 const get=k=>document.getElementById(k)
 const set=(k,j)=>{const t=get(k);t.value=j;t.dispatchEvent(new Event('change'))}
 let displays=[]
 for(const s of dataset.studies){
   set('study',s.id)
   for(const z of s.series){
    set('one',z.key)
    displays.push([document.body.dataset.selection,...['end','average','loss'].map(k=>get(k).innerText)])
   }
 }
 return displays
 })
 const expected=panel.flatMap(s=>s.series.map(t=>{
  const asUsd=v=>Math.abs(v).toLocaleString('en-US',{style:'currency',currency:'USD'})
  const x=t.values.at(-1),a=x-40000,n=t.values.filter((v,j)=>v<(t.values[j-1]??40000)-.000001).length
  return [s.id+'/'+t.key,asUsd(x),(a<0?'−':a>0?'+':'')+asUsd(a/t.values.length),n+' losing month'+(n===1?'':'s')]
 }))
 assert.deepEqual(results.map(([t,...rest])=>[t.split('/').slice(0,2).join('/'),...rest]),expected)
 await shape()
 console.log(w,x.length,results.length)
 })
}
}).catch(e=>{console.error(e);process.exitCode=1})
