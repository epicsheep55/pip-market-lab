const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict'),{pathToFileURL}=require('node:url')
const mode=process.argv[2], root=mode==='published'?path.resolve('../../../outputs/Pip-Leap/Entry'):path.resolve('affordability',mode)
assert.ok(/^(?:fixture[0-4]|run-[2-9]|published)$/.test(mode))
const doc=JSON.parse(fs.readFileSync(path.join(root,'Cost.json'),'utf8'))
const url=pathToFileURL(path.join(root,'Entry.html')).href
async function test(b,w){
 const c=await b.newContext({viewport:{width:w,height:w<700?860:1090},offline:true,locale:'en-US',serviceWorkers:'block'})
 const p=await c.newPage(),errors=[],requests=[]
 p.on('pageerror',e=>errors.push(e.message))
 p.on('console',e=>{if(e.type()==='error')errors.push(e.text().slice(0,160))})
 p.on('request',r=>requests.push(r.url()));p.setDefaultTimeout(16000)
 await p.goto(url,{waitUntil:'load'});await p.evaluate(()=>document.fonts.ready);assert.deepEqual(errors,[])
 if(process.argv.includes('shots')&&[1366,390].includes(w))await p.screenshot({path:path.resolve('affordability/'+mode+'-'+w+'.png')})
 const result=await p.evaluate(z=>{
  const $=x=>document.getElementById(x)
  const check=(v,s)=>{if(!v)throw Error(s)}
  const equal=(a,b)=>check(a===b,'different '+a+' / '+b)
  const text=id=>$(id).textContent
  const raw=JSON.parse(text('data'))
  equal(JSON.stringify(z.rows),JSON.stringify(raw.rows))
  equal(JSON.stringify(z.coverage),JSON.stringify(raw.coverage))
  const buttons=x=>Array.from($(x).querySelectorAll('button'))
  const active=x=>buttons(x).filter(b=>b.getAttribute('aria-pressed')==='true')
  let seen=0,priced=0,checks=0
  document.querySelector('details').open=true
  equal(buttons('choices').length,3)
  for(const choice of buttons('choices')){
   choice.click()
   const key=choice.dataset.key
   equal(active('choices').length,1);equal(active('choices')[0],choice)
   const c=z.coverage[key]
   equal(text('fit'),c.observed?c.fits+' / '+c.observed:'Unknown')
   equal(text('cut'),c.observed?String(c.cut):'Unknown')
   const wins=c.direct.favorable+c.bridge.favorable, n=c.direct.priced+c.bridge.priced
   equal(text('ups'),n?(wins+' / '+n):'Unknown')
   equal(buttons('timeline').length,z.openings.length)
   for(const [j,b]of buttons('timeline').entries()){
    b.click();equal(active('timeline').length,1);equal(active('timeline')[0],b)
    const s=z.openings[j],a=s.accounts[key]
    equal($('bills').hidden,!(a?.adjusted))
    if(a?.adjusted){
     const sum=[...$('stack').children].reduce((v,e)=>v+parseFloat(e.style.width),0)
     check(Math.abs(sum-100)<.001,'stack error '+sum)
     equal($('labels').children.length,4)
    }
    const rows=z.rows.filter(r=>r.index===s.index&&r.case===key)
    equal(rows.length,6)
    const entries=[...$('routes').querySelectorAll('.item')]
    equal(entries.length,6)
    for (const [i,r]of rows.entries()){
     const card=entries[i]
     equal(card.parentElement.querySelector('h3').textContent,r.asset)
     equal(card.querySelector('span').textContent,r.style==='direct'?'Direct':'Via SOL')
     const profit=card.querySelector('b')
     if(r.outcome){
      const a=r.outcome
      check(card.innerText.includes((a.sale/1e6).toFixed(6)),'proceeds')
      const expected=a.result==='favorable'?'gain':a.result==='even'?'':'loss'
      equal(profit.className,expected)
      check(text('needed').includes((a.break_even/1e6).toFixed(6)),'break even')
      priced++
     }else{
      equal(profit.textContent,'Unknown')
      if(r.detail)check(card.innerText.includes(r.detail),'missing reason')
     }
     seen++
    }
    for (const e of document.querySelectorAll('html,body,.top,main,#take,.line,.panel,.item,article,.tile,.routes,.key,#labels,button,h1,h2,footer')){
     check(!e.clientWidth||e.scrollWidth<=e.clientWidth+2,'bad fit '+e.tagName+' '+e.className+' '+e.innerText.slice(0,30))
    }
    check(!/NaN|undefined|Infinity/.test(document.body.innerText),'invalid data')
    checks++
   }
  }
  return {seen,priced,checks,links:[...document.links].map(e=>e.getAttribute('href'))}
 },doc)
 assert.equal(result.seen,doc.rows.length);assert.equal(result.priced,doc.rows.filter(e=>e.outcome).length)
 assert.equal(result.links.length,mode.startsWith('fixture')?0:4)
 for(const a of result.links)assert.ok(path.basename(a)===a&&fs.statSync(path.join(root,a)).isFile())
 assert.equal(requests.length,1);assert.deepEqual(errors,[])
 console.log(w,'ok',result.checks,result.seen,result.priced,result.links.length)
 await c.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await test(b,w)}).catch(e=>{console.error(e.stack.slice(0,690));process.exitCode=1})
