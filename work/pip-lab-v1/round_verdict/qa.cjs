const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto')
const {pathToFileURL}=require('node:url')
const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const dest=path.resolve(__dirname,'../../../outputs/Pip-Day')
const state=process.argv[2], digest=process.argv[3]
assert(['stage','live'].includes(state))
const root=state==='stage'?__dirname:dest
const hash=data=>crypto.createHash('sha256').update(data).digest('hex')
const filename=path.join(root,'Simulations.html')
const url=pathToFileURL(filename).href
assert.equal(hash(fs.readFileSync(filename)),digest)
const raw=fs.readFileSync(path.join(__dirname,'Outcomes.json'))
assert.equal(hash(raw),'82aab4c3f658daff6892b9744a990f7e2e4c497933e808ef6f11e49224877bf3')
const refs=JSON.parse(raw)
const count={lower:[11,1,7,5],standard:[11,7,1,5],stress:[11,8,0,5]}
const reason={price:'Price loss',cost:'Costs erased gain',gain:'Gain',unknown:'Missing exit'}
const amt=(v,bal=false)=>v==null?'—':(bal?'':v<0?'−':'+')+'$'+(Math.abs(v+(bal?8000000:0))/1000000).toFixed(2)
const report={page:digest,checks:0,widths:0,requests:0,keys:0,links:0,shots:{}}
const errors=[]
function save(name,b){
 const target=path.join(__dirname,name)
 if(!fs.existsSync(target))fs.writeFileSync(target,b,{flag:'wx'})
 assert.equal(hash(fs.readFileSync(target)),hash(b))
}
withBrowser(async b=>{
 for(const w of [1440,1156,1024,931,930,800,736,735,640,551,550,430,390,366,365,320,280]){
 const ctx=await b.newContext({viewport:{width:w,height:w<=430?844:965},serviceWorkers:'block',reducedMotion:'reduce'})
 const page=await ctx.newPage()
 page.on('pageerror',e=>errors.push(e.message))
 page.on('request',r=>{if(r.url()!==url)report.requests++})
 await page.route(/^https?:/,r=>r.abort())
 await page.goto(url)
 await page.evaluate(()=>document.fonts.ready)
 assert.deepEqual(await page.evaluate(()=>Array.from(document.querySelectorAll('[aria-pressed=true]')).map(b=>b.innerText)),['Standard','Broad'])
 const hrefs=await page.locator('a').evaluateAll(a=>a.map(x=>x.getAttribute('href')))
 assert.equal(hrefs.length,5)
 for(const x of hrefs){assert(fs.statSync(path.resolve(dest,x)).isFile(),x);report.links++}
 if([1440,390].includes(w)){
   const shot=await page.screenshot()
   save(state+w+'.png',shot);report.shots[w]=hash(shot)
 }
 await page.locator('summary').press('Enter')
 assert(await page.locator('details').evaluate(d=>d.open));report.keys++
 for(const m of ['standard','lower','stress'])for(const g of ['majors','solana']){
    if(g==='majors'){await page.locator('[data-mode='+m+']').press('Enter');report.keys++}
    await page.locator('[data-group='+g+']').press('Space');report.keys++
    const z=await page.evaluate(()=>{
       const e=id=>document.getElementById(id)
       const census=['price','cost','gain','unknown']
       const over=Array.from(document.querySelectorAll('td,tbody th,button,.box,main,body,.legend li,nav,.top')).filter(x=>x.clientWidth+1<x.scrollWidth).map(x=>x.innerText.slice(0,30))
       return {heading:e('sum').textContent, counts:census.map(k=>Number(e(k).textContent)), bars:census.map(k=>e('bar').querySelectorAll('.'+k).length),
       modes:Array.from(document.querySelectorAll('[aria-pressed=true]')).map(b=>b.dataset.mode||b.dataset.group),
       cells:Array.from(e('data').rows,r=>Array.from(r.cells,c=>c.textContent)),over,wide:document.documentElement.scrollWidth}
    })
    assert.equal(z.wide,w)
    assert.deepEqual(z.over,[],w+' '+JSON.stringify(z.over))
    assert.deepEqual(z.modes,[m,g])
    assert.deepEqual(z.counts,count[m]);assert.deepEqual(z.bars,count[m])
    assert.equal(z.heading,(count[m][0]+count[m][1])+' lost · '+count[m][2]+' gained')
    assert.deepEqual(z.cells,refs[m].filter(r=>r.team===g).map(r=>[r.label,''+r.trades,amt(r.before),amt(r.after),amt(r.after,true),reason[r.state]]))
    report.checks++
 }
 report.widths++
 await ctx.close()
 }
 assert.deepEqual(errors,[]);assert.equal(report.requests,0)
 save(state+'.json',JSON.stringify(report,null,2)+'\n')
 console.log(JSON.stringify(report))
}).catch(e=>{console.error(e);process.exitCode=1})
