const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict'),{pathToFileURL}=require('node:url')
const mode=process.argv[2], root=mode==='published'?path.resolve('../../../outputs/Pip-Leap/Depth'):path.resolve('depth',mode)
assert.ok(/^(?:fixture[012]|run-0[1-9]|published)$/.test(mode))
const doc=JSON.parse(fs.readFileSync(path.join(root,'Summary.json'),'utf8'))
const url=pathToFileURL(path.join(root,'Depth.html')).href
async function test(b,w){
 const c=await b.newContext({viewport:{width:w,height:w<700?861:1030},offline:true,locale:'en-US',serviceWorkers:'block'})
 const p=await c.newPage(), errors=[],requests=[]
 p.on('pageerror',e=>errors.push(e.message));p.on('console',e=>{if(e.type()==='error')errors.push(e.text().slice(0,160))})
 p.on('request',r=>requests.push(r.url()))
 p.setDefaultTimeout(7500)
 await p.goto(url,{waitUntil:'load'});await p.evaluate(()=>document.fonts.ready);assert.deepEqual(errors,[])
 const fit=async()=>assert.deepEqual(await p.evaluate(()=>Array.from(document.querySelectorAll('html,body,main,.wrap,.tiles,.panel,.tile,.cols,button,h1,h2,nav,#matrix,#example,#jumps,#deposits,.controls,.split,dl,dd')).filter(n=>n.clientWidth>0&&n.scrollWidth>n.clientWidth+2).map(n=>[n.tagName,n.className,n.clientWidth,n.scrollWidth])),[])
 await fit()

 if(process.argv.includes('shots')&&[1366,390].includes(w))await p.screenshot({path:path.resolve('depth/'+mode+'-'+w+'.png')})
 const m=await p.evaluate(()=>{
   const $=id=>document.getElementById(id)
   const nodes=id=>Array.from($(id).querySelectorAll('button'))
   let missing=0,priced=0,bad=[]
   for(const j of nodes('jumps')){
     j.click()
     if(j.getAttribute('aria-pressed')!=='true')throw Error('bad time')
     for(const b of nodes('matrix')){
       b.click()
       if(!b.getAttribute('aria-label').includes(b.dataset.token)||b.getAttribute('aria-pressed')!=='true')throw Error('bad choice')
       if(!($('coin').textContent.includes(b.dataset.token)))throw Error('token')
       if($('example').querySelector('dl')){
         priced++
         if($('example').querySelector('.sum dd').textContent!==b.querySelector('span').textContent)throw Error('sum')
       }else missing++
       if($('example').scrollWidth>$('example').clientWidth+2||document.body.scrollWidth>document.body.clientWidth+2)bad.push('fit')
     }
   }
   return {missing,priced,bad}
 })

 assert.deepEqual(m.bad,[])
 assert.equal(m.priced,doc.models.standard.delayed.priced)
 assert.equal(m.missing+m.priced,doc.n*6)
 assert.equal(await p.locator('#matrix button').count(),6)
 assert.equal(await p.locator('#jumps button').count(),doc.n)
 await p.locator('#math summary').click()
 for(const name in doc.models){
   await p.locator('#deposits').selectOption(name)
   for(const phase of ['immediate','delayed']){
     await p.locator('[data-phase='+phase+']').click()
     const r=doc.models[name][phase]
     assert.equal(await p.locator('#tiles strong').first().textContent(),r.priced+' / '+r.opportunities)
     assert.equal(await p.locator('#tiles strong').last().textContent(),'$'+(doc.models[name].min_atoms/1e6).toFixed(6))
     assert.equal(await p.locator('#paths article').count(),3)
     assert.ok((await p.locator('#pair').textContent()).includes(r.paired+' of '+r.pair_limit))
     await fit()
   }
 }
 if(doc.n>1){
    await p.locator('#prev').click();assert.equal(Number(await p.locator('#index').inputValue()),doc.n-1)
    await p.locator('#next').click();assert.equal(Number(await p.locator('#index').inputValue()),doc.n)
 }
 if(!mode.startsWith('fixture')){
   for(const h of await p.locator('footer a').evaluateAll(es=>es.map(e=>e.getAttribute('href')))){
      assert.equal(path.basename(h),h);assert.ok(fs.statSync(path.join(root,h)).isFile())
   }
 }
 assert.deepEqual(errors,[])
 assert.ok(!(await p.locator('body').innerText()).match(/undefined|NaN|Infinity/))
 assert.ok(requests.every(x=>x===url||x.startsWith('data:')))
 console.log(w,'ok',m.priced,m.missing,requests.length)
 await c.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await test(b,w)}).catch(e=>{console.error(e);process.exitCode=1})
