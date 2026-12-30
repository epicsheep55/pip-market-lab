const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict'),{pathToFileURL}=require('node:url')
const mode=process.argv[2], root=mode==='published'?path.resolve('../../../outputs/Pip-Leap/Experiments'):path.resolve('anchor/stage2')
assert.ok(['preview','published'].includes(mode))
const url=pathToFileURL(path.join(root,'Experiments.html')).href
async function test(b,w){
 const c=await b.newContext({viewport:{width:w,height:w<700?861:1030},offline:true,locale:'en-US',serviceWorkers:'block'})
 const p=await c.newPage(), errors=[],requests=[]
 p.on('pageerror',e=>errors.push(e.message));p.on('console',e=>{if(e.type()==='error')errors.push(e.text().slice(0,160))})
 p.on('request',r=>requests.push(r.url()))
 p.setDefaultTimeout(7500)
 await p.goto(url,{waitUntil:'load'});await p.evaluate(()=>document.fonts.ready);assert.deepEqual(errors,[])
 const fit=async()=>assert.deepEqual(await p.evaluate(()=>Array.from(document.querySelectorAll('html,body,main,.wrap,.tiles,.panel,.tile,.cols,button,td,#focus,nav,#grid,#worlds,#compare,table')).filter(n=>n.clientWidth>0&&n.scrollWidth>n.clientWidth+2).map(n=>[n.tagName,n.className,n.clientWidth,n.scrollWidth])),[])
 await fit()
 if(process.argv.includes('shots')&&[1366,390].includes(w))await p.screenshot({path:path.resolve('anchor/test'+w+'.png')})

 assert.equal(await p.locator('#grid button').count(),108)
 assert.equal(await p.locator('#totals strong').first().textContent(),'−5.15¢')
 assert.ok(await p.evaluate(()=>Array.from(document.querySelectorAll('#totals strong span')).every(e=>parseFloat(getComputedStyle(e).fontSize)>21)))
 await p.locator('[data-i="0"]').focus()
 await p.keyboard.press('ArrowRight')
 assert.equal(await p.locator('#grid [aria-pressed=true]').getAttribute('data-i'),'1')
 await p.locator('#explain summary').click()
 for(const [group,trades]of [['ecosystem',75],['mixed',44]]){
   await p.locator('[data-set='+group+']').click()
   for(const factor of ['primary','par','raw','stress','forward']){
     await p.locator('#price').selectOption(factor)
     const shape=await p.evaluate(()=>[document.querySelectorAll('#grid button:not(.neutral)').length,document.querySelectorAll('#grid button[tabindex="0"]').length,document.querySelectorAll('#compare .track').length])
     assert.equal(shape[1],1);assert.equal(shape[2],5)
     assert.equal(await p.locator('#totals strong').nth(1).textContent(),trades+' / 108')
     assert.equal(await p.locator('#grid button[aria-label$="cash"]').count(),108-trades)
     if(factor==='primary')assert.equal(await p.locator('#totals strong').first().textContent(),group==='mixed'?'−5.15¢':'−8.37¢')
     await fit()
   }
   await p.locator('#grid button[aria-label$="cash"]').first().click()
   assert.ok((await p.locator('#focus').textContent()).includes('Stayed in cash'))
   await p.locator('#grid button.loss').first().click()
   assert.ok((await p.locator('#focus').textContent()).includes('Modeled buy'))
 }

 await p.locator('[data-page=order]').click()
 await p.locator('#proof summary').click()
 await fit()
 assert.equal(await p.locator('#worlds button.loss').count(),4)
 assert.equal(await p.locator('#s tbody tr').nth(7).locator('td').last().textContent(),'+67')
 const picked=await p.evaluate(()=>Array.from(document.querySelectorAll('#worlds button')).map((b,i)=>{
   b.click()
   return b.getAttribute('aria-pressed')==='true' && document.querySelector('#wh').textContent.startsWith('Scenario '+i+' ')&&document.querySelector('#s tr:nth-child(8) td:last-child').textContent===b.lastChild.textContent
 }))
 assert.deepEqual(picked,Array(24).fill(true))
 await p.locator('#all').click();await fit()
 for(const h of await p.locator('footer a').evaluateAll(es=>es.map(e=>e.getAttribute('href')))){
   assert.equal(path.basename(h),h);assert.ok(fs.statSync(path.join(root,h)).isFile())
 }
 assert.deepEqual(errors,[]);assert.ok(requests.every(x=>x===url||x.startsWith('data:')))
 console.log(w,'OK',requests.length)
 await c.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await test(b,w)}).catch(e=>{console.error(e);process.exitCode=1})
