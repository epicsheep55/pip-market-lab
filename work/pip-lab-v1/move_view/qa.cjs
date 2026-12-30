'use strict'
const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const {pathToFileURL}=require('node:url'),{createHash}=require('node:crypto')
const [hash,where]=process.argv.slice(2)
assert(/^[a-f0-9]{64}$/.test(hash)&&['stage','live'].includes(where))
const proof=path.join(__dirname,'preview-'+hash.slice(0,12))
const day=path.resolve(__dirname,'../../../outputs/Pip-Day')
const page=path.join(where==='live'?day:proof,'Costs.html')
const sum=b=>createHash('sha256').update(b).digest('hex')
const checksum=p=>sum(fs.readFileSync(p))
assert.equal(checksum(page),hash)
const inputs=JSON.parse(fs.readFileSync(path.join(proof,'Inputs.json'),'utf8'))
const fixture=path.join(__dirname,'../teams/hurdle_display/Expected.json')
assert.equal(checksum(fixture),'cb0fe90b1d87f8c4cbb40a08c6170bd7cc84ffff66f3d0c204f171a2dfe6f2fc')
assert.equal(inputs.hash,hash)
assert.equal(inputs.sources['qa.cjs'],checksum(__filename))
const expected=JSON.parse(fs.readFileSync(fixture,'utf8')).cases
const file=pathToFileURL(page).href
const stats={hash,where,checker:checksum(__filename),fixture:checksum(fixture),network:0,widths:0,keyboard:0,links:0,values:0,zoom:0,fallback:0,grid:0,screens:{}}
const fmt=(x,d,min=0)=>Math.abs(x).toFixed(d).replace(/(\.\d*?[1-9])0+$/,'$1').replace(/\.0+$/,min?'.00':'')
const sign=x=>x<0?'−':x>0?'+':''
const pc=x=>sign(x)+Math.abs(x/100).toFixed(2)+'%'
const cents=x=>sign(x)+fmt(x/20000,6)+'¢'
const dollars=x=>'$'+Intl.NumberFormat('en-US',{minimumFractionDigits:2,maximumFractionDigits:7}).format(x/2000000)
async function grid(p){
 const raw=await p.evaluate(()=>{
   const results={}
   for(const planned of [420000,620000,820000]){
     for(const setup of ['none','target','tracker','bridge','both']){
       const lines=[]
       for(let bp=-1500;bp<=2500;bp++){
         const a=estimate(planned,setup,bp)
         lines.push(a.blocked?bp+'|blocked\n':[bp,a.p,a.change2,a.setup2,a.net2,a.minbp].join('|')+'\n')
       }
       results[planned+'_'+setup]=lines.join('')
     }
   }
   return results
 })
 assert.deepEqual(Object.keys(raw).sort(),Object.keys(expected).sort())
 for(const [k,lines] of Object.entries(raw)){
   assert.equal(sum(lines),expected[k].hash,k)
   stats.grid+=lines.split('\n').length-1
 }
 assert.equal(stats.grid,60015)
 const bad=await p.evaluate(()=>{
   let errors=0
   for(const args of [[420000,'none',2501],[420000,'none',-1501],[420000,'tracker',70.2],[410000,'none',20],[NaN,'none',70],[620000,'constructor',0],[620000,'__proto__',0],[620000,null,100],[620000,'none','70']]){
      try{estimate(...args)}catch(e){if(e instanceof RangeError)errors++}
   }
   return errors
 })
 assert.equal(bad,9)
}
async function inspect(p,width,scenario){
 const issues=await p.evaluate(()=>{
   const issues=[]
   if(document.documentElement.scrollWidth>innerWidth+1)issues.push('viewport')
   for(const el of document.querySelectorAll('.width,.panel,.tool,.meter,.intro,.line,.top,.select,select,button,legend,h1,h2,h3,p,dd,dt,dl,dl div,.remaining,.notes,.compare,.title,.ticks,footer nav,footer a,details,summary,#announce,#ready,#net,#balance')){
     const r=el.getBoundingClientRect()
     if(!r.width)continue
     if(r.left< -1||r.right>innerWidth+1||(el.clientWidth&&el.scrollWidth>el.clientWidth+2))
       issues.push([el.id||el.tagName,el.className,r.left,r.right,el.scrollWidth-el.clientWidth])
   }
   for(const selector of ['.top>*','.panel','.intro span','.quick button','.compare-pick>*','.picks label','.line>*','dl dt,dl dd','.notes article','footer a','.title>*','.compare>*']){
     const boxes=[...document.querySelectorAll(selector)].map(el=>el.getBoundingClientRect())
     for(let i=0;i<boxes.length;i++)for(let j=0;j<i;j++){
       let a=boxes[i],b=boxes[j]
       if(Math.min(a.right,b.right)>Math.max(a.left,b.left)+1&&Math.min(a.bottom,b.bottom)>Math.max(a.top,b.top)+1)issues.push([selector,i,j])
     }
   }
   return issues.slice(0,7)
 })
 assert.deepEqual(issues,[],JSON.stringify({width,scenario,issues}))
}
async function example(p,key,bp,modify=true){
 const data=await p.evaluate(({key,bp,modify})=>{
    const id=n=>document.getElementById(n)
    const [size,setup]=key.split('_')
    if(modify){
       document.querySelector('input[value="'+size+'"]').checked=true
       id('setup').value=setup
       id('move').value=String(bp)
       id('move').dispatchEvent(new Event('input',{bubbles:true}))
    }
    const detail=['net','principal','gross','cost','balance','minimum','mark','percent'].map(n=>id(n).textContent)
    return {detail,blocked:!id('blocked').hidden,ready:!id('ready').hidden,tone:id('announce').dataset.tone,why:id('why').textContent,aria:id('move').getAttribute('aria-valuetext'),edge:id('edge').style.left}
 },{key,bp,modify})
 const e=expected[key]
 assert.equal(data.blocked,e.blocked)
 assert.equal(data.ready,!e.blocked)
 assert.equal(data.aria,pc(bp))
 assert(data.why.length>10)
 if(!e.blocked){
   const principal=e.p,change=Number(BigInt(principal)*BigInt(10000+bp)/10000n)-principal
   const net=2*change-e.setup2-12000
   assert.deepEqual(data.detail,[cents(net),fmt(principal/10000,6)+'¢',cents(2*change),cents(-e.setup2),dollars(16560000+net),pc(e.minbp),pc(bp),pc(bp)],key+' '+bp)
   assert.equal(data.tone,net>0?'gain':net<0?'loss':'even')
   assert(Math.abs(parseFloat(data.edge)-(1500+e.minbp)/40)<0.0001)
 }else{
   assert.deepEqual(data.detail,['No purchase','','','','','','',pc(bp)])
   assert.equal(data.tone,'wait')
 }
 stats.values++
}
async function test(b,width,js){
 const ctx=await b.newContext({viewport:{width,height:width<540?844:930},deviceScaleFactor:1,javaScriptEnabled:js})
 const p=await ctx.newPage(),errors=[],requests=[]
 p.setDefaultTimeout(2000)
 p.on('pageerror',e=>errors.push(e.message))
 p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,100))})
 p.on('request',r=>requests.push(r.url()))
 await p.route(/^https?:/,r=>{stats.network++;return r.abort()})
 await p.goto(file)
 await p.evaluate(()=>document.fonts.ready)
 assert.deepEqual(errors,[])
 assert.equal(await p.locator('h1:visible').count(),1)
 assert.equal(await p.locator('form,iframe,object,img,video').count(),0)
 const hrefs=await p.locator('a').evaluateAll(links=>links.map(el=>el.getAttribute('href')))
 assert.deepEqual(hrefs.sort(),[...Object.keys(inputs.links),'#model'].sort())
 for(const link of hrefs){
   if(link[0]==='#')assert.equal(await p.locator(link).count(),1)
   else {assert.equal(checksum(path.resolve(day,link)),inputs.links[link]);stats.links++}
 }
 await inspect(p,width,'default')
 if(!js){
   assert.equal(await p.locator('#tool:visible').count(),0)
   assert((await p.locator('.fallback:visible').innerText()).includes('0.0281¢'))
   stats.fallback++
 }else{
   assert.equal(await p.locator('#tool:visible').count(),1)
   await example(p,'820000_none',70,false)
   if([1440,390].includes(width)){
     const buf=await p.screenshot({fullPage:true})
     const dst=path.join(proof,where+'-'+width+'.png')
     if(!fs.existsSync(dst))fs.writeFileSync(dst,buf,{flag:'wx'})
     assert.equal(checksum(dst),sum(buf))
     stats.screens[width]=sum(buf)
   }
   if(width===1440){
     await grid(p)
     for(const [key,e] of Object.entries(expected)){
       for(const bp of [-1500,0,70,2500,...(e.blocked?[]:[e.minbp-1,e.minbp])])await example(p,key,bp)
     }
     await p.locator('#reset').click()
   }
   await p.locator('#move').focus()
   await p.keyboard.press('ArrowRight')
   await example(p,'820000_none',71,false)
   await p.keyboard.press('ArrowLeft')
   await example(p,'820000_none',70,false)
   await p.locator('[data-bp="-500"]').click()
   await example(p,'820000_none',-500,false)
   await p.locator('#setup').selectOption('bridge')
   await example(p,'820000_bridge',-500,false)
   await inspect(p,width,'with bridge')
   await p.locator('#before').click()
   await example(p,'820000_bridge',1340,false)
   await p.locator('#first').click()
   await example(p,'820000_bridge',1341,false)
   assert.equal(await p.locator('#first[aria-pressed=true]').count(),1)
   await p.locator('[data-bp="-500"]').click()
   await p.locator('[value="620000"]').check()
   await example(p,'620000_bridge',-500,false)
   await inspect(p,width,'blocked')
   assert.equal(await p.locator('#compare:visible').count(),0)
   await p.locator('#back').click()
   assert.equal(await p.locator('#setup:focus').count(),1)
   await example(p,'620000_none',-500,false)
   await p.locator('[data-bp="1500"]').click()
   await example(p,'620000_none',1500,false)
   await p.locator('#reset').click()
   await example(p,'820000_none',70,false)
   await p.locator('summary').focus()
   await p.keyboard.press('Enter')
   assert.equal(await p.locator('details[open]').count(),1)
   await inspect(p,width,'expanded')
   if([1440,975].includes(width)){
     await p.evaluate(()=>document.body.style.zoom='200%')
     await inspect(p,width,'zoom')
     stats.zoom++
   }
   stats.keyboard+=3
   stats.widths++
 }
 assert.deepEqual(errors,[])
 assert.deepEqual(requests,[file])
 await ctx.close()
}
withBrowser(async b=>{
 for(const w of [1440,1280,1140,1024,975,900,871,870,811,800,761,760,720,672,610,541,506,505,440,390,375,371,370,365,350,320,300,280])await test(b,w,true)
 for(const w of [1440,320])await test(b,w,false)
 assert.equal(stats.network,0)
 const dst=path.join(proof,'qa-'+where+'.json'),data=JSON.stringify(stats)+'\n'
 if(!fs.existsSync(dst))fs.writeFileSync(dst,data,{flag:'wx'})
 assert.equal(fs.readFileSync(dst,'utf8'),data)
 console.log(JSON.stringify(stats))
}).catch(e=>{console.error(String(e.stack).slice(0,1180));process.exitCode=1})
