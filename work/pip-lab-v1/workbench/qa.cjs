const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const assert=require('node:assert/strict'),path=require('node:path'),fs=require('node:fs')
const {pathToFileURL,fileURLToPath}=require('node:url')
const [folder,mode]=process.argv.slice(2)
assert(/^(?:live|review-[a-f0-9]{10})$/.test(folder))
assert(['mini','all','visual'].includes(mode))
const dest=path.resolve(__dirname,'../../../outputs/Pip-Workbench')
const source=folder==='live'?dest:path.join(__dirname,folder)
const file=pathToFileURL(path.join(source,'Start.html')).href
const checks={widths:0,views:0,accounts:0,trades:0,cases:0,events:0,links:0,curves:0}
const errors=[]
async function go(b,w){
 const ctx=await b.newContext({viewport:{width:w,height:w<600?855:999},serviceWorkers:'block',offline:true,locale:'en-US',colorScheme:'dark'})
 const p=await ctx.newPage(),calls=[]
 p.on('request',req=>calls.push(req.url()))
 p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,150))})
 p.on('pageerror',e=>errors.push(e.stack.slice(0,259)))
 p.setDefaultTimeout(4000)
 await p.goto(file)
 await p.evaluate(()=>document.fonts.ready)
 assert.deepEqual(errors,[])
 checks.widths++
 const snap=async(tag,full=false)=>{
  if(![1440,390].includes(w)||mode==='mini')return
  await p.screenshot({path:path.join(__dirname,folder+'-'+w+'-'+tag+'.png'),fullPage:full})
 }
 const probe=async(tag)=>{
  const r=await p.evaluate(()=>{
   const issues=[...document.querySelectorAll('html,body,header,main,section,article,aside,.row,.panel,button,h1,h2,p,nav,.intro,.trade,.mainGrid,.action,.money,.floorLabel,.tableRow,.under,.impact,.quad,.chip,.stats>div,footer')].filter(x=>x.clientWidth&&x.scrollWidth>x.clientWidth+2).map(x=>[x.className||x.id||x.tagName,x.scrollWidth-x.clientWidth,x.innerText.slice(0,34)])
   if(/undefined|NaN|Infinity|\[object Object\]|\bnull\b/.test(document.body.innerText))issues.push('bad numbers')
   const ids=[...document.querySelectorAll('[id]')].map(x=>x.id)
   if(new Set(ids).size!==ids.length)issues.push('duplicate id')
   if(document.querySelectorAll('nav [aria-current=page]').length!==1)issues.push('page')
   return issues
  })
  if(r.length)errors.push({w,tag,r:r.slice(0,4)})
  checks.views++
 }
 const link=async id=>{
  await p.locator('nav a[href="#'+id+'"]').click()
  await p.locator('section#'+id).waitFor()
  await probe(id)
 }
 const value=async k=>p.locator('#'+k).innerText()
 assert.equal(await value('amount'),'$8.08')
 assert.equal(await value('gain'),'+$0.0778')
 await probe('initial')
 await snap('results')
 await p.locator('#study').selectOption('3')
 assert.equal(await value('amount'),'Unknown')
 assert.match(await value('readDecision'),/2018-10-19/)
 await probe('missing')
 await p.locator('#results details summary').click()
 await probe('checks')
 await p.locator('#study').selectOption('1');await p.locator('#markets').selectOption('solana')
 await probe('first')
 await p.locator('#openRef').click()
 assert.equal(await p.locator('#rule').inputValue(),'2-majors-fixed')
 await link('reserve')
 await snap('core')
 await p.locator('[data-preset="gap"]').click()
 assert.equal(await value('gateTitle'),'Unsold position')
 await p.locator('#breakdown summary').click()
 assert.match(await value('exact'),/4\.980038/)
 await probe('unsettled')
 await p.locator('[data-preset="good"]').click()
 await probe('repeat')
 assert.match(await value('eventRows'),/\$916\.42/)
 await p.locator('.period[data-key="2"]').click()
 assert.match(await value('eventRows'),/−\$8\.00/)
 await snap('steps',true)
 await link('notebook')
 const links=await p.evaluate(()=>[...document.querySelectorAll('a')].map(x=>x.getAttribute('href')))
 for(const href of links){
  if(href.startsWith('#')){assert.equal(await p.locator(href).count(),1);continue}
  const u=new URL(href,pathToFileURL(path.join(dest,'Start.html')).href)
  assert.equal(u.protocol,'file:')
  const target=fileURLToPath(u),check=path.dirname(target)===dest?path.join(source,path.basename(target)):target
  assert(fs.statSync(check).isFile(),href)
  if(u.hash)assert(fs.readFileSync(check,'utf8').includes('id="'+u.hash.slice(1)+'"'),href)
  checks.links++
 }
 if(mode==='all'&&[1440,320].includes(w)){
  await link('results')
  const counts=await p.evaluate(()=>{
   let n=0,trades=0,curves=0
   for(let k of [1,2,3])for(let g of k===3?['earlier']:['majors','solana']){
    $('study').value=k;loadMarket(g)
    if(all('.tableRow[aria-pressed=true]').length!==1)throw Error('table navigation')
    for(const x of cohort){
     $('rule').value=x.key;$('rule').onchange()
     if(current.key!==x.key||$('amount').textContent!==(x.primary===null?'Unknown':money(START+x.primary))||$('saleFooter').hidden!==!x.sales)throw Error('summary '+x.key)
     if(document.documentElement.scrollWidth>window.innerWidth+1)throw Error('overflow '+x.key)
     for(const i of new Set([1,Math.ceil(x.sales/2),x.sales])){
      if(!x.sales)break
      $('point').value=i;$('point').oninput()
      if(!$('pointText').textContent.includes(when(x.ledger[i-1][3])))throw Error('sale')
      trades++
     }
     n++
    }
   }
   for(let i=0;i<=20;i++){$('tick').value=i;$('tick').oninput();if($('tickGain').textContent!==delta(model.curve[i],6))throw Error('cost step');curves++}
   return {n,trades,curves}
  })
  assert.equal(counts.n,54);checks.accounts+=counts.n;checks.trades+=counts.trades;checks.curves+=counts.curves
  await link('reserve')
  const z=await p.evaluate(()=>{
   let n=0,t=0
   for(const [index,c]of floor.cases.entries()){
    const [high,l,shock,path,fees,mode,cap]=c[0].split('/')
    ;[high,shock,path,fees,mode,cap].forEach((x,k)=>$(pickers[k]).value=x)
    lockLevel=Number(l);j=0;renderCases()
    if(activeCase.s.case!==c[0]||all('.floorCard[aria-pressed=true]').length!==1||all('.period').length!==floor.events[index].length)throw Error('floor case')
    if(n%72===0&&document.documentElement.scrollWidth>window.innerWidth+1)throw Error('case overflow '+n)
    for(const [i,e]of activeCase.rows.entries()){
     breakdown(i);t++
     if(!$('exact').textContent.includes(money(e.locked,false,6))||$('gateTitle').textContent!==gateTitles[e.gate]||all('.period[aria-pressed=true]').length!==1)throw Error('payment '+n+' '+i)
    }
    n++
   }
   return {n,t}
  })
  assert.equal(z.n,768);assert.equal(z.t,3840)
  checks.cases+=z.n;checks.events+=z.t
 }
 assert.deepEqual(calls,[file])
 await ctx.close()
}
withBrowser(async b=>{
 for(const w of (mode==='all'?[1440,1111,1024,941,940,768,741,710,570,560,415,390,355,320]:[1440,390,320]))await go(b,w)
 assert.deepEqual(errors.slice(0,5),[])
 console.log(JSON.stringify(checks))
}).catch(e=>{console.error(String(e.stack).slice(0,1230));process.exitCode=1})
