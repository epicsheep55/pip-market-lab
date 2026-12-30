// Compare the complete 320px missing-value screen after fresh offline loads.
'use strict'
const fs = require('node:fs'), path = require('node:path')
const crypto = require('node:crypto'), assert = require('node:assert/strict')
const {pathToFileURL} = require('node:url')
const {withBrowser} = require('../../../pip-next-lab/lab.cjs')
const hash = bytes => crypto.createHash('sha256').update(bytes).digest('hex')
const report = {width:320, height:844, runs:[]}
async function capture(browser, rel) {
  const file = path.resolve(__dirname,rel), uri = pathToFileURL(file).href
  const ctx = await browser.newContext({viewport:{width:320,height:844},offline:true,
    serviceWorkers:'block',locale:'en-US',timezoneId:'America/Los_Angeles',
    hasTouch:true,colorScheme:'dark',reducedMotion:'reduce'})
  const errors = [], requests = []
  await ctx.route('**/*',route=>{
    if (route.request().url()!==uri) {errors.push('Unexpected request');return route.abort()}
    requests.push('document')
    return route.continue()
  })
  const p = await ctx.newPage()
  p.on('pageerror',e=>errors.push(e.name))
  p.on('console',m=>{if(m.type()==='error')errors.push(m.type())})
  await p.goto(uri)
  await p.evaluate(async()=>{
    await document.fonts.ready
    const slider = document.querySelector('#stake')
    slider.value='80'
    slider.dispatchEvent(new Event('input',{bubbles:true}))
    for(const [key,option] of Object.entries({days:'365',when:'later',market:'solana',cost:'standard'}))
      document.querySelector('#'+key+' [data-choice="'+option+'"]').click()
    const select = document.querySelector('#method')
    select.value='1'
    select.dispatchEvent(new Event('change',{bubbles:true}))
    document.querySelector('#when [data-choice=later]').focus({preventScroll:true})
    scrollTo(0,0)
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
  })
  assert.equal(await p.locator('#metrics strong').nth(1).innerText(),'Unknown')
  assert.equal(await p.locator('.hole').innerText(),'No closing value')
  const data = await p.evaluate(()=>({
    text:document.body.innerText,
    boxes:[...document.querySelectorAll('body *')].map(e=>{
      const rect=e.getBoundingClientRect()
      return [e.tagName,rect.x,rect.y,rect.width,rect.height]
    }),
    height:document.documentElement.scrollHeight
  }))
  const shot=await p.screenshot({fullPage:true,animations:'disabled'})
  assert.deepEqual(errors,[])
  assert.deepEqual(requests,['document'])
  const r = {file:path.basename(file),page:hash(fs.readFileSync(file)),
    text:hash(data.text),boxes:hash(JSON.stringify(data.boxes)),height:data.height,
    screenshot:hash(shot),requests,errors}
  const dest = path.join(__dirname,r.file.split('.')[0]+'-320.png')
  if(!fs.existsSync(dest))fs.writeFileSync(dest,shot,{flag:'wx'})
  assert.equal(hash(fs.readFileSync(dest)),r.screenshot)
  await ctx.close()
  return r
}
withBrowser(async browser=>{
  report.browser=browser.version()
  const a=await capture(browser,'../View-1b86bffc1414.html')
  const b=await capture(browser,'../../../../outputs/Pip-Strategies/Progress.html')
  report.runs.push(a,b)
  for(const field of ['text','boxes','height','screenshot'])assert.equal(a[field],b[field],field)
  const target=path.join(__dirname,'Compare.json')
  const bytes=JSON.stringify(report,null,2)+'\n'
  if(!fs.existsSync(target))fs.writeFileSync(target,bytes,{flag:'wx'})
  assert.equal(fs.readFileSync(target,'utf8'),bytes)
  console.log(bytes)
}).catch(e=>{console.error(e);process.exitCode=1})
