const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const {pathToFileURL,fileURLToPath}=require('node:url')
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto')
const opt=process.argv[2],shots=process.argv.includes('shots')
assert.match(opt,/^(?:qa-[a-z0-9]{1,12}|stage|published)$/)
const pub=opt==='published',preview=opt.startsWith('qa-')
const dir=path.resolve(pub?'../../../outputs/Pip-Leap/DayTwo':'second_move/'+opt)
const hash=preview?'0'.repeat(64):crypto.createHash('sha256').update(fs.readFileSync(path.join(dir,'DayTwo.zip'))).digest('hex')
const names=preview?['full','partial','empty','lone']:['DayTwo']
async function check(b,w){
 const c=await b.newContext({offline:true,serviceWorkers:'block',locale:'en-US',viewport:{width:w,height:w>700?955:815}})
 const p=await c.newPage(),errors=[],calls=[],starts=[]
 p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,150))})
 p.on('pageerror',m=>errors.push(String(m).slice(0,150)))
 p.on('request',r=>calls.push(r.url()))
 p.setDefaultTimeout(9500)
 for(const s of names){
  const url=pathToFileURL(path.join(dir,s+'.html')).href
  starts.push(url)
  await p.goto(url)
  await p.evaluate(()=>document.fonts.ready)
  assert.deepEqual(errors,[])
  assert.equal(await p.locator('#digest').textContent(),hash)
  assert.equal(await p.locator('#source').textContent(),preview?'Synthetic check only':'Public prices')
  if(pub||!preview)for(const el of await p.locator('a').all()){
    const href=new URL(await el.getAttribute('href'),url)
    if(href.protocol==='https:'){
     assert.equal(href.href,'https://developers.binance.com/en/docs/products/spot/faqs/market_data_only')
    }else{
     assert.equal(href.protocol,'file:')
     if(pub||!href.href.includes('/../')&&!/\/(?:Desk\/Today|Pip-Markets\/AfterTheVote)\.html/.test(href.href))assert.ok(fs.statSync(fileURLToPath(href)).isFile())
    }
  }
  if(shots&&[1366,390].includes(w)&&s===names[0]){
    await p.screenshot({fullPage:false,path:'second_move/check-'+opt+'-'+w+'.png'})
    if(w===1366)await p.locator('#sectors').screenshot({path:'second_move/gaps-'+opt+'.png'})
  }
  const initial=await p.locator('#headline').textContent()
  const issues=await p.evaluate(()=>{
   const bad=[]
   const node=s=>document.querySelector(s)
   const all=s=>[...document.querySelectorAll(s)]
   const data=JSON.parse(node('#prices').textContent)
   function inspect(label){
     const visible='body,main,article,section,.panel,.cards,.filters,.card,.flex,.toggles,button,summary,fieldset,legend,.overline,.bline,.axis,.pairRow,.pairRow>*,.pilotRow,.pilotRow>*,.small,.clip,.cards>article>*,h1,h2,details,header,footer,#pilotScores,.pager'
     const cuts=all(visible).filter(el=>el.clientWidth&&el.scrollWidth>el.clientWidth+2)
     if(cuts.length)bad.push([label,'clip',cuts.slice(0,2).map(el=>[el.className||el.tagName,el.scrollWidth-el.clientWidth,el.textContent.slice(0,20)])])
     if(/NaN|undefined|Infinity|_SCRIPT_|_PRICES_|\bnull\b/.test(document.body.innerText))bad.push([label,'missing label'])
   }
   const set=(name,val,kind='change')=>{
     const n=node('#'+name); n.value=val;n.dispatchEvent(new Event(kind))
   }
   if(all('#bars .bline').length!==Object.keys(data.groups).length||all('#pilotRows .pilotRow').length!==9||all('#named article').length!==2)bad.push('counts')
   const days=node('#earlier').innerText
   const qty=n=>Math.min(n,8)===all('.pairRow').length
   const rate=s=>s===null?'—':(s>0?'+':s<0?'−':'')+(Math.abs(s)>0&&Math.abs(s)<.00005?'<0.0001':Math.abs(s).toFixed(Math.abs(s)>0&&Math.abs(s)<.005?4:2))+'%'
   all('details').forEach(d=>d.open=true)
   for(const i of [0,1,2,0]){
     all('[data-choice]')[i].click()
     const a=data.rates[i]
     if(all('button[aria-pressed=true]').length!==1||node('[data-choice][aria-pressed=true]').dataset.choice!==String(i))bad.push([i,'selected'])
     if(rate(a.leads.mean)!==node('#gainers').textContent||rate(a.controls.mean)!==node('#peers').textContent||node('#earlier').innerText!==days)bad.push([i,'calculation'])
     if(!node('#support').textContent.startsWith(data.count+' of 120 pairs'))bad.push('count summary')
     const cond={all:120,paired:data.count,missing:120-data.count,up:a.leads.positive,down:a.leads.n-a.leads.positive-a.leads.flat}
     for(const [val,n]of Object.entries(cond)){
       set('coverage',val)
       if(!qty(n)||!node('#count').textContent.endsWith(n+' pairs'))bad.push([val,'n',n])
       inspect(i+' '+val)
     }
     node('#reset').click()
     const probe=data.pairs[0].first
     set('filter',probe.toLowerCase(),'input')
     if(!all('.pairRow').length||!node('.pairRow b').textContent.replace(' / ','').includes(probe))bad.push('search first')
     set('filter','fake_zzz','input')
     if(!qty(0)||!node('#prev').disabled||!node('#next').disabled)bad.push('no results')
     node('#reset').click()
     if(!qty(120)||!node('#prev').disabled||node('#next').disabled)bad.push('reset')
     if(i===1){
       for(const [team,n]of Object.entries(data.groups)){
         set('team',team)
         if(!qty(n))bad.push(['category',team])
         inspect(team)
       }
       node('#reset').click()
       for(let j=0;j<15;j++){
          if(!node('#count').innerText.startsWith(String(8*j+1)+'–'))bad.push(['pagination',j])
          inspect('page'+j)
          node('#next').click()
       }
       if(!node('#next').disabled)bad.push('pager boundary')
       node('#prev').click()
       if(node('#next').disabled)bad.push('pager back')
       node('#reset').click()
     }
   }
   return bad.slice(0,4)
  })
  if(issues.length)throw Error(JSON.stringify({w,s,issues}))
  assert.equal(await p.locator('#headline').textContent(),initial)
  await p.locator('button[data-choice="1"]').press('Enter')
  assert.equal(await p.locator('button[aria-pressed=true]').getAttribute('data-choice'),'1')
  assert.deepEqual(errors,[])
 }
 assert.deepEqual(calls,starts)
 await c.close()
 console.log(w,names.length,'views checked')
}
withBrowser(async b=>{
 const sizes=process.argv.includes('short')?[390,320]:[1366,390,1000,768,560,352,320]
 for(const w of sizes)await check(b,w)
}).catch(e=>{console.log(String(e.stack||e).slice(0,1100));process.exitCode=1})
