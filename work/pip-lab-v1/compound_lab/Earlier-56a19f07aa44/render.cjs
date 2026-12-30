'use strict'
const fs=require('fs'),path=require('path'),assert=require('assert/strict'),crypto=require('crypto')
const {fileURLToPath,pathToFileURL}=require('url')
const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const [which,tag,level]=process.argv.slice(2)
const product='Reinvest.html'
assert((/^View-[a-f0-9]{12}\.html$/.test(which)||which===product)&&/^[a-zA-Z0-9]+$/.test(tag))
const file=path.join(__dirname,which===product?'../../../outputs/Pip-Strategies':'',which)
const href=pathToFileURL(file).href
const stamp=crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex')
const save=path.join(__dirname,tag)
fs.mkdirSync(save)
const checks=[],errors=[]
const json=n=>JSON.parse(fs.readFileSync(path.join(__dirname,'..',n),'utf8'))
const rates=json("teams/compound_review/Reference.json")
const ledgers={mix:json("teams/moving_size/Paths.json"),selection:json("teams/moving_policy/Paths.json")}

async function run(b,w){
 const c=await b.newContext({viewport:{width:w,height:900},deviceScaleFactor:1,offline:true,serviceWorkers:'block',reducedMotion:'reduce',hasTouch:w<=500})
 try{
  const p=await c.newPage()
  p.setDefaultTimeout(4500)
  p.on('pageerror',e=>errors.push(String(e).slice(0,131)))
  p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,177))})
  p.on('request',q=>{if(q.url()!==href&&!q.url().startsWith('data:'))errors.push('unexpected request')})
  await p.goto(href)
  await p.evaluate(()=>document.fonts.ready)
  for(const u of await p.evaluate(()=>Array.from(document.links,l=>l.href)))assert(u.startsWith('file:')&&fs.existsSync(fileURLToPath(u)))
  const snapshot=async(id,selector,shot=true)=>{
   const result=await p.evaluate(()=>{
    const all=[...document.querySelectorAll('h1,h2,h3,dt,dd,label,.entry,.field,.stat,.stat strong,button,a,summary,.text,li,th,td,.intro,p,.seg,.space,.summary,.triplet>div,section,.rail,.options,.panel')]
    const bad=all.filter(el=>!el.matches(".sr,#skip:not(:focus)")&&el.clientWidth&&el.getClientRects().length&&el.scrollWidth>el.clientWidth+2)
    return {problems:bad.map(v=>v.nodeName+' '+v.textContent.slice(0,43)).slice(0,3),wid:document.documentElement.scrollWidth}
   })
   if(result.wid!==w||result.problems.length)errors.push([w,id,result])
   checks.push([w,id])
   if(shot&&[320,390,880,1440].includes(w)){
    await p.evaluate(key=>{if(key)document.querySelector(key).scrollIntoView({block:'start'});else window.scrollTo(0,0)},selector)
    await p.mouse.move(1,1)
    await p.screenshot({path:path.join(save,w+'-'+id+'.png'),fullPage:false})
   }
  }
  const press=async(id,ch)=>{
   const btn=p.locator('#'+id+' button[data-choice="'+ch+'"]')
   if(w<=500)await btn.tap()
   else{await btn.focus();await p.keyboard.press('Enter')}
   assert.equal(await btn.getAttribute('aria-pressed'),'true')
   assert.equal(await p.locator('#'+id+' button[aria-pressed=true]').count(),1)
  }
  const txt=key=>p.locator('#'+key).textContent()
  const asCash=s=>Number(s.replace(/[+$,]/g,'').replace('−','-'))
  const money=(v,d=4)=>(v==null?'Unknown':'$'+(v/1e6).toFixed(d))

  assert.equal(await txt('goalBalance'),'$88,000')
  assert.equal(await txt('pointAmount'),'$42,716.46 balance')
  await snapshot('home')
  await snapshot('month','#first')
  await snapshot('tests','#tests')
  await p.keyboard.press('Tab')
  assert.equal(await p.evaluate(()=>document.activeElement.id),'skip')
  await p.keyboard.press('Enter')
  await p.locator('#point').focus()
  await p.keyboard.press('End')
  assert.equal(await p.locator('#point').inputValue(),'12')
  assert.equal(await txt('pointAmount'),'$88,000.00 balance')
  for(const r of rates.horizons){
   await press('years',r.months/12)
   assert.equal(asCash(await txt('goalBalance')),r.ending_usd)
   const a=await p.locator('#facts dd').allTextContents()
   assert.equal(a[0],r.monthly.nearest_percent+'%')
   assert.equal(a[1],r.effective_12_month.nearest_percent+'%')
   assert.equal(a[2],'Month '+r.constant_rate_gains_usd.first_month_at_least_4000)
   const samples=await p.evaluate(()=>{
    const arr=[],el=document.querySelector('#point')
    for(let i=1;i<=Number(el.max);i++){
     el.value=i;el.dispatchEvent(new Event('input'))
     arr.push([document.querySelector('#pointAmount').textContent,document.querySelector('#chosenMonth').textContent,document.querySelector('#targetPlot .focus').cx.baseVal.value])
    }
    return arr
   })
   let start=40000
   assert.equal(r.months,samples.length)
   for(const [i,[v,g,x]]of samples.entries()){
    const end=40000*Math.pow(r.ending_usd/40000,(i+1)/r.months)
    assert(Math.abs(asCash(v.split(' ')[0])-end)<0.00501)
    assert(Math.abs(asCash(g.split(' · ')[1])-(end-start))<0.00501)
    assert(i===0||x>samples[i-1][2])
    start=end
   }
   await snapshot('years'+r.months,'#horizon',r.months===120)
  }
  for(const z of ['lose','spend','keep']){
   await press('action',z)
   const body=await txt('actionNote')
   if(z==='lose')assert(body.includes('33.33%'))
   if(z==='spend')assert(body.includes('10%'))
   if(z==='keep')assert(body.includes('9.09%'))
  }
  for(const [rate,n]of [[.5,602],[1,233],[2,83],[5,16]]){
   await press('rate',rate)
   const m=await p.locator('#waitMetrics strong').allTextContents()
   assert.equal(asCash(m[0]),400000/rate)
   assert.equal(m[1],'Month '+n)
   assert.equal(m[2],(100*(Math.pow(1+rate/100,12)-1)).toFixed(2)+'%')
   assert((await txt('laterNote')).includes('Month '+(n-1)))
   await snapshot('later'+n,'#later',n===602)
  }
  await p.locator('.evidence details summary').click()
  for(const rule of ['mix','selection']){
   await press('rule',rule)
   for(const period of ['year','full']){
    await press('period',period)
    const len=period==='year'?12:16
    for(const cost of ['higher','lower','standard']){
     await press('fee',cost)
     const a=ledgers[rule]['moving|'+cost],b=ledgers[rule]['flat|'+cost]
     const actual=await p.locator('#totals strong').allTextContents()
     const exp=[a[period].end,a[period].net/len,a[period].net-b[period].net]
     for(let i=0;i<3;i++)assert(Math.abs(asCash(actual[i])-exp[i]/1e6)<0.005001)
     const m0=a.monthly.slice(0,len).find(x=>x.end>=44000e6)
     if(m0){
      const next=a.trades.find(x=>new Date(x[2]*1000).toISOString().slice(0,7)>m0.month)
      const amt=(next[7]/1e6).toFixed(2)
      assert((await txt('thresholdBody')).replace(/,/g,'').includes('$'+amt))
     }else assert((await txt('thresholdBody')).includes('No month closed at $44,000'))
     const table=await p.evaluate(()=>[...document.querySelectorAll('#book tbody tr')].map(v=>[...v.cells].slice(1).map(x=>[x.firstChild.textContent,x.lastChild.textContent])))
     assert.equal(table.length,len)
     for(let i=0;i<len;i++){
      for(let j=0;j<2;j++){
       const m=[a,b][j].monthly[i]
       for(let k=0;k<2;k++)assert(Math.abs(asCash(table[i][j][k])-[m.net,m.end][k]/1e6)<0.005001)
      }
     }
     assert.equal(await p.locator('#evidencePlot polyline').count(),2)
     assert.equal(await p.locator('#resultsGrid tbody tr').count(),8)
     const label=rule+period+cost
     await snapshot(label,'#tests',label==='selectionfullhigher')
    }
   }
  }
  await snapshot('details','#resultsGrid')
  await p.locator('details.sources>summary').click()
  await snapshot('methods','#method',false)
 }finally{await c.close()}
}
withBrowser(async b=>{
 for(const w of level==='all'?[1440,1280,1150,1031,1030,920,881,880,811,810,781,780,711,710,690,688,630,541,540,501,430,408,407,390,367,355,350,320]:[1440,390,320])await run(b,w)
}).catch(e=>errors.push(e.stack.slice(0,704))).finally(()=>{
 fs.writeFileSync(path.join(save,'Check.json'),JSON.stringify({stamp,checks,errors},null,2),{flag:'wx'})
 console.log(stamp,checks.length,errors.length,JSON.stringify(errors.slice(0,3)))
 if(errors.length)process.exitCode=1
})
