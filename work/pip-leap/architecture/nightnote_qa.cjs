const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict'),{pathToFileURL}=require('node:url')
const mode=process.argv[2],shots=process.argv.includes('shots')
assert.ok(['layout','published'].includes(mode)||/^n[0-9]+-r[0-9]+-r[0-9]+-[0-9]+$/.test(mode))
const root=path.resolve('../../../outputs/Pip-Leap/Desk')
const target=path.resolve('desk/night-checks');assert(fs.statSync(target).isDirectory())
const published=mode!=='layout'
async function test(browser,w){
 const c=await browser.newContext({viewport:{width:w,height:960},offline:true,serviceWorkers:'block',locale:'en-US'})
 const p=await c.newPage()
 const errs=[],contacts=[]
 p.on('pageerror',e=>errs.push(String(e)))
 p.on('request',r=>contacts.push(r.url()))
 p.on('console',m=>{if(m.type()==='error')errs.push(m.text().slice(0,100))})
 const modes=published?[mode]:[0,1,2,3,4,5]
 for(const n of modes){
  const html=n==='published'?path.join(root,'Today.html'):published?path.resolve('desk/copies/'+n+'.html'):path.join(target,'layout-'+n+'.html')
  const url=pathToFileURL(html).href;contacts.length=0
  await p.goto(url,{waitUntil:'load'})
  await p.evaluate(()=>document.fonts.ready)
  assert.deepEqual(errs,[])
  assert.deepEqual(contacts.filter(r=>!r.startsWith('data:')),[url])
  const cards=p.locator('[data-brief]')
  assert.equal(await p.locator('h1').count(),1)
  assert.match(await p.locator('h1').textContent(),/What worked/)
  assert.equal(await p.locator('#overnight').count(),1)
  if(!published)assert.equal(await cards.count(),n<2?3:4)
  else assert.ok([3,4].includes(await cards.count()))
  const bad=await p.evaluate(()=>{
    const all=[...document.querySelectorAll('html,body,#overnight,#overnight *,.intro,.intro h2')]
    const labels=all.filter(el=>el.scrollWidth>el.clientWidth+2&&el.clientWidth>0).map(el=>[el.tagName,el.className])
    const children=[...document.querySelectorAll('#overnight article')].map(x=>x.getBoundingClientRect())
    for(const [i,a] of children.entries())for(const b of children.slice(i+1))
      if(Math.min(a.right,b.right)-Math.max(a.left,b.left)>1&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>1)labels.push('overlap')
    if(document.querySelector('.intro').getBoundingClientRect().top<document.querySelector('#overnight').getBoundingClientRect().bottom)labels.push('header overlap')
    return labels
  })
  assert.deepEqual(bad,[])
  const words=await p.locator('#overnight').innerText()
  assert(!/\b(undefined|NaN|Infinity|null)\b/i.test(words))
  assert.equal(words.includes('Synthetic layout check')||words.includes('SYNTHETIC LAYOUT CHECK'),!published)
  const hs=await p.locator('#overnight a').evaluateAll(ns=>ns.map(n=>n.getAttribute('href')))
  for(const h of hs){
    if(h[0]==='#'){assert.equal(await p.locator(h).count(),1);continue}
    assert.ok(h.startsWith('../')&&!h.slice(3).includes('..'))
    if(published)assert(fs.statSync(path.resolve(root,h)).isFile())
  }
  if(shots&&(published||n===3)&&[1366,390].includes(w))await p.locator('#overnight').screenshot({path:path.join(target,mode+'-'+w+'.png')})
 }
 console.log('verified',w,modes.length)
 await c.close()
}
withBrowser(async b=>{for(const w of [1366,390,320,768,696,695,1000])await test(b,w)}).catch(e=>{console.log(String(e.stack).slice(0,600));process.exitCode=1})
