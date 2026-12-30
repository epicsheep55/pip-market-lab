'use strict'
const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const {pathToFileURL}=require('node:url'),{createHash}=require('node:crypto')
const [pin,name,mode,where]=process.argv.slice(2)
assert(/^[0-9a-f]{64}$/.test(pin)&&['Morning.html','Afternoon.html','Guide.html'].includes(name))
assert(['all','shots'].includes(mode)&&['stage','live'].includes(where))
const proof=path.join(__dirname,'proof-'+pin.slice(0,12))
const day=path.resolve(__dirname,'../../../outputs/Pip-Day')
const page=path.join(where==='live'?day:proof,name)
const checksum=f=>createHash('sha256').update(fs.readFileSync(f)).digest('hex')
assert.equal(checksum(page),pin)
const links=JSON.parse(fs.readFileSync(path.join(proof,'Links.json'),'utf8'))
const route=pathToFileURL(page).href
const stats={pin,name,mode,where,net:0,layers:0,widths:0,links:0,keys:0}
const data={
 recovery:['$6.22','−$1.78','68','−$0.81','−$0.41','−$0.42','−$0.14','$4.70','208','+140','−$1.52'],
 continuation:['$6.23','−$1.77','112','−$0.25','−$0.69','−$0.69','−$0.14','$5.66','186','+74','−$0.57']
}
async function verify(b,width){
 const context=await b.newContext({viewport:{width,height:width<500?844:930},deviceScaleFactor:1,javaScriptEnabled:false})
 const p=await context.newPage(),errors=[],requests=[]
 p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,160))})
 p.on('pageerror',e=>errors.push(e.message))
 p.on('request',q=>requests.push(q.url()))
 await p.route(/^https?:/,r=>{stats.net++;return r.abort()})
 await p.goto(route)
 await p.evaluate(()=>document.fonts.ready)
 assert.deepEqual(errors,[])
 assert.equal(await p.locator('script,form,iframe').count(),0)
 assert.equal(await p.locator('h1').count(),1)
 assert.equal(await p.locator('input[type=radio]').count(),2)
 const layout=async()=>{
  const o=await p.evaluate(()=>{
   const e=[]
   if(document.documentElement.scrollWidth>innerWidth+1)e.push('viewport')
   for(const el of document.querySelectorAll('main,.reports a,.card,ol li,.example,.sheet>div,.method,header,nav,.foot,nav a,dt,dd,.pick>label,.facts,h1,h2,[data-field]')){
    const r=el.getBoundingClientRect()
    if(!r.width)continue
    if(el.scrollWidth>el.clientWidth+2&&el.clientWidth>0||r.left< -1||r.right>innerWidth+1)e.push([el.tagName,el.className,el.textContent.slice(0,17)])
   }
   const a=[...document.querySelectorAll('nav a,.reports a,.pick>label,.sheet>div')].map(e=>e.getBoundingClientRect()).filter(r=>r.width)
   for(let i=0;i<a.length;i++)for(let j=0;j<i;j++){
     const x=a[i],y=a[j]
     if(Math.min(x.right,y.right)-Math.max(x.left,y.left)>1&&Math.min(x.bottom,y.bottom)-Math.max(x.top,y.top)>1)e.push('overlap')
   }
   return e
  })
  assert.deepEqual(o,[],'layout at '+width+' '+JSON.stringify(o))
 }
 const layer=async id=>{
   assert.deepEqual(await p.locator('.sheet:visible').evaluateAll(els=>els.map(e=>e.id)),[id])
   const values=await p.locator('#'+id+' [data-field]').allTextContents()
   assert.deepEqual(values,data[id])
   assert.equal(await p.locator('#'+id+' [data-field]:visible').count(),values.length)
   await layout()
   stats.layers++
   if(mode==='shots')await p.screenshot({path:path.join(proof,where+'-'+width+'-'+id+'.png'),fullPage:true})
 }
 const local=await p.locator('a').evaluateAll(els=>els.map(e=>e.getAttribute('href')))
 assert.deepEqual([...new Set(local.filter(s=>s[0]!=='#'))].sort(),Object.keys(links).sort())
 for(const url of local){
  if(url[0]==='#'){assert.equal(await p.locator(url).count(),1)}
  else assert.equal(checksum(path.resolve(day,url)),links[url])
  stats.links++
 }
 await layer('recovery')
 await p.locator('#first').focus()
 await p.keyboard.press('ArrowRight')
 assert(await p.locator('#next').isChecked())
 assert(await p.locator('#next:focus-visible').count())
 await layer('continuation')
 await p.keyboard.press('Tab')
 assert.equal(await p.locator('summary:focus').count(),1)
 await p.keyboard.press('Enter')
 assert.equal(await p.locator('details[open]').count(),1)
 await layout()
 await p.keyboard.press('Space')
 assert.equal(await p.locator('details[open]').count(),0)
 await p.locator('label[for=first]').click()
 assert(await p.locator('#first').isChecked())
 assert.deepEqual(requests,[route])
 assert.deepEqual(errors,[])
 stats.keys+=4
 stats.widths++
 await context.close()
}
withBrowser(async b=>{
 const widths=mode==='all'?[1440,1280,1180,1100,1025,1024,1020,992,768,761,760,700,621,620,540,480,414,391,390,375,360,329,328,320,280]:[1440,390,320]
 for(const w of widths)await verify(b,w)
 const result=JSON.stringify(stats),dest=path.join(proof,mode+'-'+where+'.json')
 if(!fs.existsSync(dest))fs.writeFileSync(dest,result+'\n',{flag:'wx'})
 assert.equal(fs.readFileSync(dest,'utf8'),result+'\n')
 console.log(result)
}).catch(e=>{console.error(String(e.stack).slice(0,1400));process.exitCode=1})
