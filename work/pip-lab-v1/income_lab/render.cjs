'use strict'
const fs=require('fs'),path=require('path'),assert=require('assert/strict'),crypto=require('crypto')
const {fileURLToPath,pathToFileURL}=require('url')
const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const [which,tag,level]=process.argv.slice(2)
assert(/^(Plan-[a-f0-9]{12}|Income)\.html$/.test(which)&&/^[a-zA-Z0-9]+$/.test(tag))
const file=path.join(__dirname,which==='Income.html'?'../../../outputs/Pip-Strategies':'',which)
const href=pathToFileURL(file).href
const stamp=crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex')
const save=path.join(__dirname,tag)
fs.mkdirSync(save)
const checks=[],errors=[]
async function run(b,w){
 const c=await b.newContext({viewport:{width:w,height:900},deviceScaleFactor:1,offline:true,serviceWorkers:'block',reducedMotion:'reduce',hasTouch:w<=500})
 try{
  const p=await c.newPage()
  p.setDefaultTimeout(4000)
  p.on('pageerror',e=>errors.push(String(e).slice(0,111)))
  p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,177))})
  p.on('request',q=>{if(q.url()!==href&&!q.url().startsWith('data:'))errors.push('unexpected request')})
  await p.goto(href)
  await p.evaluate(()=>document.fonts.ready)
  for(const u of await p.evaluate(()=>Array.from(document.links,l=>l.href)))assert(u.startsWith('file:')&&fs.existsSync(fileURLToPath(u)))
  assert.equal(await p.locator('#cap').innerText(),'$400,000')
  const snapshot=async id=>{
    const result=await p.evaluate(()=>{
     const all=[...document.querySelectorAll('h1,h2,dt,dd,label,.entry,.field,.stat,.stat strong,.box,#out,button,a,summary,.error,.text,.note,p,figcaption,.pill')]
     const problems=all.filter(el=>el.clientWidth&&el.getClientRects().length&&el.scrollWidth>el.clientWidth+2)
     return {problems:problems.map(v=>v.textContent.slice(0,45)),wid:document.documentElement.scrollWidth}
    })
    if(result.wid!==w||result.problems.length)errors.push([w,id,result])
    checks.push([w,id])
    if([320,390,880,1440].includes(w)&&['pace','scale','growth','years','empty','extreme','depleted','trial'].includes(id)){
      await p.mouse.move(1,1)
      await p.screenshot({path:path.join(save,w+'-'+id+'.png'),fullPage:level==='all'})
    }
  }
  const go=async key=>{
    const btn=p.locator('button[data-view='+key+']')
    if(w<=500)await btn.tap()
    else{await btn.focus();await p.keyboard.press('Enter')}
    assert.equal(await btn.getAttribute('aria-pressed'),'true')
    assert(await p.locator('#out .box').first().isVisible())
  }
  const set=async (key,v)=>await p.locator('#val'+key).fill(String(v))
  await snapshot('pace')
  const audit=await p.evaluate(()=>{
    const capture=[]
    for(const a of document.querySelectorAll('#sample button')){
      a.click()
      for(const q of document.querySelectorAll('#costs button')){
       q.click()
       capture.push([a.dataset.value,q.dataset.value,document.querySelector('#scaled').innerText,document.querySelector('#idle').innerText,
         Array.from(document.querySelectorAll('.month span'),el=>el.innerText),document.documentElement.scrollWidth])
      }
    }
    return capture
  })
  const label=nv=>(nv<0?'−':nv>0?'+':'')+(Math.abs(nv)/1000000).toLocaleString('en-US',{style:'currency',currency:'USD'})
  assert.equal(audit.length,8)
  const load=f=>JSON.parse(fs.readFileSync(path.join(__dirname,'../teams/scale_question/'+f+'.json'),'utf8'))
  const books=load('Accounts'),months=load('Monthly')
  for(const [season,fee,scaled,idle,six,width] of audit){
   const find=(z,caseId)=>z.case===caseId&&z.window===season&&z.rate===fee
   assert.equal(scaled,label(books.find(v=>find(v,'scaled')).net))
   assert.equal(idle,label(books.find(v=>find(v,'idle')).net))
   assert.deepEqual(six,months.filter(v=>find(v,'scaled')).map(v=>label(v.net)))
   assert.equal(width,w)
  }
  await snapshot('trial')
  await p.locator('#reset').click()
  assert.equal(await p.locator('#scaled').innerText(),'+$661.20')

  await set('M','')
  assert(await p.locator('#valM').getAttribute('aria-invalid')==='true'&&!await p.locator('#cap').count())
  await snapshot('empty')
  await set('M','4347');await set('j','1.15')
  assert.equal(await p.locator('#cap').innerText(),'$378,000')
  await set('M',1000000);await set('j','0.01');await set('Y',1);await set('f',1)
  await snapshot('extreme')
  await p.locator('#reset').click()
  await go('scale')
  assert.equal(await p.locator('#gain').innerText(),'$400.00')
  assert((await p.locator('#out').innerText()).includes('$45,073.00'))
  await snapshot('scale')
  await set('r',0)
  assert.equal(await p.locator('#valr').getAttribute('aria-invalid'),'true')
  await set('r','.2');assert.equal(await p.locator('#valr').getAttribute('aria-invalid'),'true')
  await set('r','0.29');await set('M',29)
  assert.equal(await p.locator('#incomeCap').innerText(),'$120,000')
  await set('B',1000000000);await set('j',10);await set('r','0.01');await set('M',1000000)
  await snapshot('maxscale')
  await go('growth');await p.locator('#reset').click()
  assert.equal(await p.locator('#combined').innerText(),'$1,169,513.50')
  assert.equal(await p.locator('#alone').innerText(),'$60.90')
  await snapshot('growth')
  await set('C',1000000);await set('Y',80);await set('g',50);await set('w','0.01')
  await snapshot('maxgrowth')
  await set('g',-50)
  await snapshot('negative')
  await go('years');await p.locator('#reset').click()
  assert.equal(await p.locator('#end0').innerText(),'$1,215,964.86')
  assert.equal(await p.locator('#end1').innerText(),'$1,168,056.54')
  await snapshot('years')
  await set('r',60)
  assert((await p.locator('#out').innerText()).includes('$44,482.45'))
  await snapshot('depleted')
  await p.locator('main>details summary').first().click()
  await snapshot('source')
 }finally{await c.close()}
}
withBrowser(async b=>{
 for(const w of level==='all'?[1440,1150,1031,1030,990,930,881,880,816,680,621,620,501,460,420,390,367,366,350,320]:[1440,390,320])await run(b,w)
}).catch(e=>errors.push(e.stack.slice(0,500))).finally(()=>{
 fs.writeFileSync(path.join(save,'Check.json'),JSON.stringify({stamp,checks,errors},null,2),{flag:'wx'})
 console.log(stamp,checks.length,errors.length,errors.slice(0,3))
 if(errors.length)process.exitCode=1
})
