'use strict'
const {local,withBrowser,links,assert,measures,view,fs,path}=require('../../../explore/qa.cjs')
const {pathToFileURL}=require('node:url')
const {createHash}=require('node:crypto')
const digest=a=>createHash('sha256').update(fs.readFileSync(a)).digest('hex')
const p=path.join(__dirname,'Breakdown.html')
const ref=path.resolve(__dirname,'../../evidence/round30/Reference.json')
const expected=JSON.parse(fs.readFileSync(ref,'utf8')).groups
const test={p,href:pathToFileURL(p).href,pin:digest(p)}
assert.equal(test.pin,'7e253cfef9e42cc48c6a371e815ac3682c56579d18ef5aafb5db67a4c773bfe9')
assert.equal(fs.realpathSync(p).toLowerCase(),p.toLowerCase())
const raw=fs.readFileSync(p,'utf8')
assert(!/<(iframe|object|embed|form|base|video|audio)\b/i.test(raw)&&!/<script[^>]*\bsrc\s*=/i.test(raw))
assert(raw.includes("default-src 'none'")&&raw.includes('Content-Security-Policy'))
const widths=[390,1280,320,350,360,412,480,560,739,740,741,930,931,1512]
withBrowser(async b=>{
 let checked=0, opened=0
 for(const width of widths)await local(b,test,width,width>930?1050:900,async q=>{
  assert.equal((await links(q,test)).length,3)
  assert.equal(await q.locator('details[open]').count(),1)
  if([390,1280,320].includes(width))await view(q,test,width)
  for(const mode of ['guard','all']){
   await q.locator('[data-mode="'+mode+'"]').click()
   for(const value of [50,75,82,0]){
    const btn=q.locator('[data-value="'+value+'"]')
    if(value===75){await btn.focus();await q.keyboard.press('Enter')}else await btn.click()
    const key=(mode==='guard'?'eligible_':'all_')+(value||'sizes'), target=expected[key]
    const data=await q.evaluate(()=>({
      numbers:[...document.querySelectorAll('.tile b')].map(t=>Number(t.textContent)),
      selected:[...document.querySelectorAll('button[aria-pressed=true]')].map(t=>t.dataset.mode||t.dataset.value),
      groups:document.querySelectorAll('details').length,
      cases:document.querySelectorAll('li').length,
      reasons:Object.fromEntries([...document.querySelectorAll('.reason')].map(d=>[d.classList[1],Number(d.querySelector('b').textContent)]))
    }))
    assert.deepEqual(data.selected,[mode,String(value)])
    assert.deepEqual(data.numbers,[target.rows,target.markets,target.repeats,0])
    assert.equal(data.groups,target.market_sizes)
    assert.equal(data.cases,target.rows)
    assert.deepEqual(data.reasons,Object.fromEntries(Object.entries(target.causes).filter(x=>x[1])))
    if(data.groups>1){
      const title=q.locator('summary').first()
      await title.focus();await q.keyboard.press('Enter')
      assert.equal(await q.locator('details[open]').count(),1)
      opened++
    }
    await q.evaluate(()=>document.querySelectorAll('details').forEach(el=>el.open=true))
    assert.equal(await q.locator('li:visible').count(),target.rows)
    const m=await measures(q)
    assert.deepEqual(m.issues,[])
    assert(m.hot.every(x=>x[2]>=35))
    assert(!/undefined|@@|NaN|Infinity/.test(await q.innerText('body')))
    checked++
   }
  }
 })
 const out=JSON.stringify({checked,widths,opened,program:digest(__filename),pin:test.pin,reference:digest(ref)},null,2)+'\n'
 const target=path.join(__dirname,'Layout.json')
 if(!fs.existsSync(target))fs.writeFileSync(target,out,{flag:'wx'})
 assert.equal(fs.readFileSync(target,'utf8'),out)
 console.log('verified',checked,'layouts;',opened,'keyboard reveals;',test.pin)
}).catch(e=>{console.error(e);process.exitCode=1})
