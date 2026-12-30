'use strict'
const fs=require("fs"),path=require("path"),crypto=require("crypto"),assert=require("assert/strict"),{pathToFileURL,fileURLToPath}=require("url")
const {withBrowser}=require("../../pip-next-lab/lab.cjs")
const [name,tag,mode]=process.argv.slice(2)
assert(/^(Lab-[0-9a-f]{12}|Decisions)\.html$/.test(name)&&/^[A-Za-z0-9]+$/.test(tag))
const file=path.join(__dirname,name==='Decisions.html'?'../../../outputs/Pip-Strategies':'',name)
const dir=path.join(__dirname,tag)
fs.mkdirSync(dir)
const digest=crypto.createHash("sha256").update(fs.readFileSync(file)).digest('hex')
assert(name==='Decisions.html'||name.includes(digest.slice(0,12)))
let checks=[],errors=[]
const url=pathToFileURL(file).href
async function run(b,w){
 const c=await b.newContext({offline:true,viewport:{width:w,height:w<681?844:950},serviceWorkers:'block',deviceScaleFactor:1})
 try{
  const p=await c.newPage()
  p.setDefaultTimeout(5000)
  p.on('pageerror',e=>errors.push(e.message))
  p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,140))})
  p.on('request',r=>{if(r.url()!==url&&!r.url().startsWith('data:'))errors.push('unexpected request')})
  await p.goto(url);await p.evaluate(()=>document.fonts.ready)
  assert.equal(errors.length,0,errors.join(' '))
  const links=await p.evaluate(()=>Array.from(document.links,a=>a.href))
  for(const target of links)assert(target.startsWith('file:')&&fs.existsSync(fileURLToPath(target)))
  const take=async key=>{
    const snap=await p.evaluate(()=>{
     const nodes=[...document.querySelectorAll('button,a,summary,input,.big,.lane,.tile,.cell,.choiceLine,dd,.label,.period')]
     const issues=nodes.filter(v=>v.clientWidth&&v.scrollWidth>v.clientWidth+2&&v.getClientRects().length).map(v=>v.textContent.slice(0,40))
     return {width:document.documentElement.scrollWidth,issues}
    })
    if(snap.width!==w||snap.issues.length)errors.push([w,key,snap])
    if([320,390,1440,900].includes(w))await p.screenshot({path:path.join(dir,w+'-'+key+'.png'),fullPage:mode==='all'})
    checks.push({w,key,links:links.length,...snap})
  }
  await take('start')
  await p.locator('#poolTime button').nth(1).focus()
  await p.keyboard.press('Enter')
  assert.equal(await p.locator('#settlement .big').innerText(),'Unknown')
  await take('unknown')
  await p.locator('#costDetail summary').click()
  await p.locator('#price').focus();await p.keyboard.press('Home')
  assert((await p.locator('#ratioText').innerText()).startsWith('6 of 6'))
  await p.keyboard.press('End')
  assert((await p.locator('#ratioText').innerText()).startsWith('0 of 6'))
  await take('charges')
  await p.locator('a[href="#hold"]').focus();await p.keyboard.press('Enter')
  assert(await p.locator('#hold').isVisible())
  await p.goBack()
  assert(await p.locator('#pools').isVisible())
  assert.equal(await p.evaluate(()=>location.hash),'')
  await p.goForward()
  assert(await p.locator('#hold').isVisible())
  await take('later')
  await p.locator('#years button').first().click()
  await p.locator('#longCost button').last().click()
  await p.locator('#remove button').last().click()
  await take('early')
  await p.locator('a[href="#rounds"]').click()
  await take('short')
  if(await p.locator('#times').count()){
    const layouts=await p.evaluate(async()=>{
      const errs=[]
      for(const b of document.querySelectorAll('#shortCost button')){
        b.click()
        for(const [i,t] of [...document.querySelectorAll('#times button')].entries()){
          t.click()
          if(innerWidth!==document.documentElement.scrollWidth)errs.push('width')
          if(t.getAttribute('aria-pressed')!=='true'||!document.querySelector('#detailTime').textContent.startsWith(t.querySelector('strong').textContent))errs.push('selection')
          if(document.querySelectorAll('#bounds .cell').length!==12)errs.push('bounds')
          if(document.querySelectorAll('#outcomes .choiceLine').length!==7)errs.push('controls')
          for(const v of document.querySelectorAll('#rounds .cell,#rounds span,#rounds .choiceLine,#rounds .period,#rounds .big,#rounds .period span,#rounds h3')){
            if(v.clientWidth&&v.getClientRects().length&&v.scrollWidth-v.clientWidth>1)errs.push([i,v.textContent.slice(0,35)])
          }
        }
      }
      return errs
    })
    if(layouts.length)errors.push([w,layouts.slice(0,6)])
  }
  await p.locator('a[href="#filters"]').focus()
  await p.keyboard.press('Enter')
  assert(await p.locator('#filters').isVisible())
  assert.equal(await p.locator('#pick-five .filterChange').innerText(),'+2.42¢')
  assert.equal(await p.locator('#filterRule').inputValue(),'10')
  await take('filters')
  await p.locator('#filterRule').focus()
  await p.keyboard.press('Home')
  assert.equal(await p.locator('#pick-turn .filterChange').innerText(),'−52.39¢')
  await take('turnover')
  await p.locator('#filterGroup button').last().click()
  assert.equal(await p.locator('#filters .missing h3').innerText(),'Missing sale price')
  await take('gap')
  await p.locator('#filterTime button').first().click()
  await p.locator('#filterRule').selectOption('8')
  assert.equal(await p.locator('#filters .missing h3').innerText(),'One canceled purchase')
  const sweep=await p.evaluate(()=>{
    const problems=[]
    const rows=[...document.querySelectorAll('#filterRule option')]
    let count=0,excluded=0,third=0
    for(const group of document.querySelectorAll('#filterGroup button')){
      group.click()
      for(const period of document.querySelectorAll('#filterTime button')){
        period.click()
        for(const option of rows){
          const drop=document.querySelector('#filterRule')
          drop.value=option.value
          drop.dispatchEvent(new Event('change'))
          count++
          const id=[group.dataset.v,option.value,period.dataset.v]
          if(document.querySelector('#filters .missing')){
            excluded++
            if(document.querySelector('#filters .forecast,#filters .filterCard'))problems.push([id,'stale'])
          }
          if(document.querySelector('#pick-turn'))third++
          if(innerWidth!==document.documentElement.scrollWidth)problems.push([id,'width'])
          for(const v of document.querySelectorAll('#filters .box,#filters .label,#filters strong,#filters dd,#filters dt,#filters p,#filters h3')){
            if(v.clientWidth&&v.getClientRects().length&&v.scrollWidth-v.clientWidth>2)problems.push([id,v.textContent.slice(0,35)])
          }
        }
      }
    }
    return [count,excluded,third,problems.slice(0,8)]
  })
  assert.deepEqual(sweep.slice(0,3),[48,7,3])
  if(sweep[3].length)errors.push([w,sweep[3]])
  await p.goBack()
  assert(await p.locator('#rounds').isVisible())
  await p.goBack()
  assert(await p.locator('#hold').isVisible())
  if(mode==='all'){
   await p.locator('a[href="#pools"]').click()
   await p.locator('#setup button').last().click()
   await p.locator('#cut button').last().click()
   await p.locator('#exitRule button').last().click()
   await p.locator('#poolTime button').last().click()
   await take('last')
  }
 }finally{await c.close()}
}
withBrowser(async b=>{
 for(const w of mode==='all'?[1440,1260,1051,1050,960,901,900,805,768,690,681,680,540,460,391,390,360,351,350,320]:[1440,390,320])await run(b,w)
}).catch(e=>{errors.push(String(e).slice(0,400))}).finally(()=>{
 const out={digest,checks,errors}
 fs.writeFileSync(path.join(dir,'Layout.json'),JSON.stringify(out,null,2),{flag:'wx'})
 console.log(digest,checks.length,errors.length,errors.slice(0,5))
 if(errors.length)process.exitCode=1
})
