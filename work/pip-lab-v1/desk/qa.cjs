const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const {pathToFileURL}=require('node:url')
const target=process.argv[2]||'draft', minimal=process.argv[3]==='quick',shots=process.argv[3]==='shots'
assert(['live','draft'].includes(target))
const src=path.resolve(__dirname,target==='live'?'../../../outputs/Pip-Lab':'draft','Lab.html')
const file=pathToFileURL(src).href
async function run(b){
 const sizes=minimal?[1336,390]:[1440,1091,1024,971,768,610,390,350,320]
 let paths=0,unknown=0,visited=0,total=0
 const errors=[],overflow=[],replay=[]
 for(const w of sizes){
  const ctx=await b.newContext({viewport:{width:w,height:w>800?1000:844},locale:'en-US',colorScheme:'dark',offline:true,serviceWorkers:'block'})
  const page=await ctx.newPage()
  page.on('pageerror',e=>errors.push(e.message))
  page.on('console',msg=>{if(msg.type()==='error')errors.push(msg.text().slice(0,120))})
  page.on('request',q=>{if(!q.url().startsWith(file)&&!q.url().startsWith('data:'))errors.push('unexpected connection')})
  page.setDefaultTimeout(5500)
  await page.goto(file)
  await page.evaluate(()=>document.fonts.ready)
  assert.deepEqual(errors,[])
  const txt=id=>page.locator('#'+id).textContent()
  const click=id=>page.locator(id).click()
  const visit=async(id)=>{
    if(id!=='results')await click('nav a[href="#'+id+'"]')
    await page.locator('#'+id).waitFor({state:'visible'})
    assert.equal(await page.locator('nav a[aria-current=page]').getAttribute('href'),'#'+id)
    const problem=await page.evaluate(()=>{
      const notes=[]
      if(document.documentElement.scrollWidth>window.innerWidth+1)notes.push('page '+document.documentElement.scrollWidth)
      for(const item of document.querySelectorAll('header a,.choice,.cell b, #levels button,#cur, #play,.chip,#ledgerNote,.gate b,.sheet h2,footer a,.titleLine,#equity,.pager, .caption,#rank,#stats,.call, #zero, code,.numbers,#timeline, .whyLine, .splitLine, .allRules, #net96, #cause96')){
        if(item.clientWidth&&item.scrollWidth>item.clientWidth+2)notes.push(item.className+' '+item.textContent.slice(0,27)+' '+(item.scrollWidth-item.clientWidth))
        if(item.clientWidth&&item.getBoundingClientRect().right>innerWidth+1)notes.push(item.tagName+' out')
      }
      if(/\b(?:NaN|undefined|infinity)\b/i.test(document.body.innerText))notes.push('bad number')
      return notes
    })
    if(problem.length)overflow.push([w,id,problem.slice(0,4)])
    if(shots&&[1440,390].includes(w)){
      await page.evaluate(()=>scrollTo(0,0))
      await page.screenshot({path:path.join(__dirname,'..','logs','lab-'+target+'-'+w+'-'+id+'.png'),fullPage:true})
    }
    visited++
  }
  await visit('results')
  assert.equal(await txt('net'),'+$0.30')
  assert.equal(await txt('equity'),'$8.30')
  assert.equal(await page.locator('#rank button').count(),12)
  if(w===sizes[0]||w===390){
    await click('#play')
    await page.waitForFunction(()=>Number(document.querySelector('#slider').value)>2&&Number(document.querySelector('#slider').value)<600)
    await click('#play')
    const pct=await page.locator('#slider').inputValue()
    assert(Number(pct)>0&&Number(pct)<1000)
    replay.push(pct)
    await click('#end')
    assert.equal(await txt('equity'),'$8.30')
    await click('#prev')
    assert.match(await txt('pages'),/^7–12/)
    await click('#next')
    assert.match(await txt('pages'),/^1–6/)
    await click('[data-cost=stress]')
    assert.equal(await txt('net'),'−$0.06')
    const log=await page.evaluate(()=>{
      const $=q=>document.querySelector(q),d=JSON.parse($('#data').textContent)
      const change=(sel,value)=>{$(sel).value=value;$(sel).dispatchEvent(new Event('change'))}
      const check=(b,s)=>{if(!b)throw Error(s)}
      let gaps=0,num=0,rows=0
      for(const [key,book]of Object.entries(d.views)){
        const [group,phase,fee]=key.split('/')
        change('#group',group);change('#phase',phase);$('[data-cost='+fee+']').click()
        let last=Infinity
        for(const el of document.querySelectorAll('.choice')){
          const rec=book[+el.dataset.rule-1]
          check((rec.net??-Infinity)<=last,'sort')
          last=rec.net??-Infinity
          el.click()
          check($('#ruleTitle').textContent===rec.title,'labels')
          check(document.querySelectorAll('#gateChecks>div').length===6,'gate count')
          check($('#net').textContent===el.querySelector('b').textContent,'pnl')
          check($('#ledger').children.length===Math.min(6,rec.n),'ledger')
          check($('#graph').querySelector('circle')&& !/NaN|Infinity|undefined/.test($('#graph').innerHTML),'graph')
          check($('#equity').textContent==='$'+((8000000+rec.closed_net)/1000000).toFixed(2),'terminal')
          if(rec.net===null){
            check($('#net').textContent==='Open'&&$('#snapshot').textContent.includes('Missing exit'),'gap')
            gaps++
          }
          rows+=rec.n;num++
        }
      }
      return [num,rows,gaps]
    })
    assert.deepEqual(log,[216,18269,26])
    paths+=log[0];total+=log[1];unknown+=log[2]
  }
  assert.equal(await page.locator('#gateChecks>div').count(),6)
  await visit('endurance')
  assert.equal(await txt('equity96'),'$9.01')
  assert.equal(await txt('net96'),'+$1.01')
  await click('[data-fee=stress]')
  assert.equal(await txt('net96'),'−$0.53')
  await click('[data-set=omit_ZEC]')
  assert.equal(await txt('net96'),'−$2.01')
  await click('[data-fee=standard]')
  assert.equal(await txt('net96'),'−$0.56')
  await page.locator('#point96').focus()
  await page.keyboard.press('Home')
  assert.equal(await txt('equity96'),'$8.00')
  await click('#final96')
  assert.equal(await txt('equity96'),'$7.44')
  await click('[data-fee=lower]')
  assert.equal(await txt('equity96'),'$8.44')
  await click('[data-set=all]')
  assert.equal(await txt('equity96'),'$10.07')
  await visit('reserve')
  assert.match(await txt('pockets'),/\$100\.00/)
  assert.match(await txt('zero'),/\$900\.00/)
  await click('#levels button[value="100"]')
  assert.equal((await txt('pockets')).split('$50.00').length,3)
  await page.locator('#lossPc').focus()
  await page.keyboard.press('Home')
  assert.match(await txt('leftAfter'),/\$100\.00/)
  await page.keyboard.press('PageUp')
  assert.match(await txt('leftAfter'),/\$95\.00/)
  await page.keyboard.press('End')
  await click('[data-formula=marginal20]')
  assert.match(await txt('pockets'),/\$32\.80/)
  await click('[data-formula=no_split]')
  assert.match(await txt('zero'),/Nothing remains/)
  await click('[data-formula=delayed]')
  assert.match(await txt('pockets'),/\$40\.00/)
  await page.selectOption('#formula','immediate')
  await click('#levels button[value="1000"]')
  assert.match(await txt('pockets'),/\$89\.44/)
  assert.match(await txt('zero'),/\$910\.56/)
  await click('#levels button[value="8"]')
  assert.match(await txt('zero'),/\$0\.00/)
  await click('#levels button[value="100000"]')
  assert.match(await txt('pockets'),/\$99,105\.57/)
  await page.evaluate(()=>{const slider=document.getElementById('lossPc'); slider.value=5;slider.dispatchEvent(new Event('input'))})
  assert.match(await txt('leftAfter'),/<0.1% total loss/)
  assert.match(await txt('zero'),/44\.72/)
  await page.locator('#balance').fill('7')
  assert.match(await txt('pockets'),/Enter/)
  await visit('proof')
  assert.equal(await page.locator('#gateCount>div').count(),7)
  assert.match(await txt('facts'),/6,096/)
  assert.equal(await txt('hash'),'01ae3c4c1905c2eaf96897c562fcb1ad9a0ad4fc260c80b824b34848256e415b')
  for(const link of await page.locator('a[download]').evaluateAll(aa=>aa.map(n=>n.getAttribute('href')))){
    assert(fs.statSync(path.resolve(path.dirname(src),link)).isFile())
  }
  await click('nav a[href="#results"]')
  await page.locator('#results').waitFor({state:'visible'})
  assert.deepEqual(errors,[])
  await ctx.close()
 }
 if(overflow.length)console.error(JSON.stringify(overflow))
 assert(overflow.length===0)
 console.log(JSON.stringify({target,sizes,visited,paths,total,unknown,replay,errors}))
}
withBrowser(run).catch(e=>{console.error(e.stack.slice(0,740));process.exitCode=1})
