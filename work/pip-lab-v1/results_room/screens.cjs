const path=require("node:path"),fs=require("node:fs"),assert=require("node:assert/strict"),{pathToFileURL,fileURLToPath}=require("node:url"),crypto=require("node:crypto")
const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const [file,label,kind='normal']=process.argv.slice(2)
assert(/^(View-[a-f0-9]{12}|Start)\.html$/.test(file)&&/^[A-Za-z0-9]{1,18}$/.test(label))
const dir=path.resolve(__dirname,label)
const full=file==='Start.html'?path.resolve(__dirname,'../../../outputs/Pip-Strategies/Start.html'):path.join(__dirname,file)
const sum=crypto.createHash("sha256").update(fs.readFileSync(full)).digest("hex")
assert(file==='Start.html'||file.includes(sum.slice(0,12)))
fs.mkdirSync(dir)
const uri=pathToFileURL(full).href
let checks=[],errors=[],requests=[]
async function inspect(browser,width){
 const c=await browser.newContext({viewport:{width,height:width<520?846:966},deviceScaleFactor:1,offline:true})
 const p=await c.newPage()
 p.on('pageerror',e=>errors.push(e.message))
 p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,255))})
 p.on('request',q=>{if(q.url()!==uri&&!q.url().startsWith('data:'))requests.push(q.url().slice(0,112))})
 await p.goto(uri)
 await p.evaluate(()=>document.fonts.ready)
 assert.deepEqual(errors,[])
 await p.waitForSelector('html[data-ready=yes]',{timeout:3600})
 await p.addStyleTag({content:'* { transition-duration:0s!important; }'})
 for (const k of ['vibe','breezy','jev','bees']){
   if(k!=='vibe')await p.locator('[data-case="'+k+'"]').click()
   await p.mouse.move(3,3)
   await p.evaluate(()=>window.scrollTo(0,0))
   await p.evaluate(()=>new Promise(requestAnimationFrame))
   const f=await p.evaluate(()=>({
     heading:document.querySelector('#end').textContent,context:document.querySelector('#take').textContent,active:document.querySelector('#summary').dataset.study,
     gap:[...document.querySelectorAll('[data-gap]')].map(x=>Number(x.dataset.gap)),w:document.documentElement.scrollWidth,
     links:[...document.querySelectorAll('#links a')].map(x=>x.href)
   }))
   for(const s of f.links)if(s.startsWith('file:'))assert(fs.statSync(fileURLToPath(s)).isFile())
   assert.equal(f.w,width);assert.equal(f.active,k)
   if(k==='bees')assert.deepEqual(f.gap,[15,76])
   assert.deepEqual(errors,[]);assert.deepEqual(requests,[])
   checks.push({width,...f})
   if(kind!=='compact'||(width===1440&&k==='vibe')||(width===390&&k==='bees'))await p.screenshot({path:path.join(dir,width+'-'+k+'.png'),fullPage:kind==='all'})
 }
 await c.close()
}
withBrowser(async b=>{for(const width of (kind==='compact'?[1440,390,320]:[1440,390]))await inspect(b,width)}).then(()=>{
 fs.writeFileSync(path.join(dir,'Report.json'),JSON.stringify({sum,checks,errors,requests},null,2)+'\n')
 console.log(sum,checks.length,errors,requests)
}).catch(e=>{console.error(e);process.exitCode=1})