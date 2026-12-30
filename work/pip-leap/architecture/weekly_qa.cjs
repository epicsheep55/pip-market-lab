const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict'),{pathToFileURL}=require('node:url')
const mode=process.argv[2], root=mode==='published'?path.resolve('../../../outputs/Pip-Leap/Weekly'):path.resolve('weekly/stage')
assert.ok(['preview','published'].includes(mode))
const url=pathToFileURL(path.join(root,'Weekly.html')).href
async function test(b,w){
 const c=await b.newContext({viewport:{width:w,height:w<700?861:1030},offline:true,locale:'en-US',serviceWorkers:'block'})
 const p=await c.newPage(), errors=[],requests=[]
 p.on('pageerror',e=>errors.push(e.message));p.on('console',e=>{if(e.type()==='error')errors.push(e.text().slice(0,160))})
 p.on('request',r=>requests.push(r.url()))
 p.setDefaultTimeout(7500)
 await p.goto(url,{waitUntil:'load'});await p.evaluate(()=>document.fonts.ready);assert.deepEqual(errors,[])
 const fit=async()=>assert.deepEqual(await p.evaluate(()=>Array.from(document.querySelectorAll('html,body,main,.wrap,.tiles,.panel,.tile,.cols,button,td,#focus,#bars,table')).filter(n=>n.clientWidth>0&&n.scrollWidth>n.clientWidth+2).map(n=>[n.tagName,n.className,n.clientWidth,n.scrollWidth])),[])
 await fit()
 if(process.argv.includes('shots')&&[1366,390].includes(w))await p.screenshot({path:path.resolve('weekly/test'+w+'.png')})
 await p.locator('summary').click()
 const counts=await p.evaluate(()=>{
  const t=JSON.parse(document.getElementById('data').textContent), get=id=>document.getElementById(id), counts=[]
  for(const g of ['mixed','ecosystem']){
    document.querySelector('button[data-set='+g+']').click()
    const v=t[g]
    if(document.querySelector('[aria-pressed=true]').dataset.set!==g||v.weeks.length!==74)throw Error('tab')
    for(const k of ['all','skip']){
     get('mode').value=k;get('mode').dispatchEvent(new Event('change'))
     let sum=0,complete=0
     for(let j=0;j<74;j++){
       const r=v.weeks[j],b=get('bars').children[j]
       b.click()
       const txt=get('focus').textContent
       if(!b.classList.contains('active')||get('date').value!==String(j)||!txt.includes(r.date)||!txt.includes(r.end))throw Error('week')
       if(!r.gain){if(!txt.includes(r.reason)||!b.classList.contains('gap'))throw Error('gap');continue}
       const val=r.gain.reduce((a,z,j)=>a+(k==='skip'&&r.repeat[j]?0:z),0)/2
       if(val!==r[k]||!txt.includes((Math.abs(val)/10000).toFixed(2)+'¢'))throw Error('price')
       sum+=val;complete++
     }
     if(!get('next').disabled||complete!==(g==='mixed'?74:52)||Math.abs(sum/complete-v.core.all[k==='all'?'base':'remaining'])>.00001)throw Error('rate')
     get('prev').click();if(get('date').value!=='72')throw Error('step')
     counts.push(complete)
    }
  }return counts
 })
 await p.locator('#date').focus();await p.keyboard.press('Home')
 assert.equal(await p.locator('#date').inputValue(),'0')
 assert.equal(await p.locator('#prev').isDisabled(),true)
 await fit()
 for(const h of await p.locator('a').evaluateAll(es=>es.map(e=>e.getAttribute('href')))){
  assert.equal(path.basename(h),h);assert.ok(fs.statSync(path.join(root,h)).isFile())
 }
 assert.deepEqual(errors,[]);assert.ok(requests.every(x=>x===url||x.startsWith('data:')))
 console.log(w,counts.join('/'),'ok',requests.length)
 await c.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await test(b,w)}).catch(e=>{console.log(String(e.stack).slice(0,640));process.exitCode=1})
