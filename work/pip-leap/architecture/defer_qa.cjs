const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict'),{pathToFileURL}=require('node:url')
const mode=process.argv[2],published=process.argv.includes('published')
assert.ok(['First','Both'].includes(mode))
const loc=published?path.resolve('../../../outputs/Pip-Leap/Deferrals',mode):path.resolve('defer',mode)
const data=JSON.parse(fs.readFileSync(path.join(loc,'Deferrals.json'),'utf8'))
const target=pathToFileURL(path.join(loc,'Deferrals.html')).href
async function test(b,w){
 const c=await b.newContext({viewport:{width:w,height:w<600?850:1080},offline:true,locale:'en-US',serviceWorkers:'block'})
 const p=await c.newPage(),errs=[],seen=[]
 p.on('request',r=>seen.push(r.url()))
 p.on('pageerror',e=>errs.push(e.message))
 p.on('console',e=>{if(e.type()==='error')errs.push(e.text().slice(0,120))})
 p.setDefaultTimeout(8500)
 await p.goto(target)
 await p.evaluate(()=>document.fonts.ready)
 assert.deepEqual(errs,[])
 assert.deepEqual(await p.evaluate(()=>JSON.parse(document.getElementById('data').textContent)),data)
 if(process.argv.includes('shots')&&[1366,390].includes(w))await p.screenshot({path:path.resolve('defer/'+mode+'-'+w+'.png'),fullPage:true})
 const result=await p.evaluate(d=>{
  const get=k=>document.getElementById(k),check=(c,m)=>{if(!c)throw Error(m)}
  const sizes=()=>{
   check(document.documentElement.scrollWidth<=innerWidth+1,'page too wide '+innerWidth)
   check(!/undefined|NaN|Infinity|\bnull\b/.test(document.body.innerText),'bad number')
   for(const el of document.querySelectorAll('body,header,.box,.mark,.line,.bar,dl,dd,dt,label,.status,.grid,.chart,details,summary,select,button,h1,h2,h3,p,code')){
    check(!el.clientWidth||el.scrollWidth<=el.clientWidth+2,el.tagName+' '+el.className+' '+el.textContent.slice(0,47))
   }
  }
  const number=el=>Number(el.textContent.replaceAll(',',''))
  sizes()
  document.querySelector('details').open=true
  let n=0
  for(const opt of [...get('period').options]){
   get('period').value=opt.value
   get('period').dispatchEvent(new Event('change'))
   const s=opt.value==='all'?d.overall:d.blocks.find(b=>b.key===opt.value).stats
   for(const m of ['two','one','all']){
    const b=document.querySelector('[data-tag="'+m+'"]')
    b.click()
    const t=s[m]?.count||{n:0,both:0}
    check(b.getAttribute('aria-pressed')==='true'&&document.querySelectorAll('[aria-pressed="true"]').length===1,'selection')
    check(number(get('delayed'))===t.n&&number(get('lost'))===t.both&&number(get('kept'))===s.both-t.both,'values')
    check(get('chart').hidden===(t.n===0),'bar state')
    if(t.n){
     const items=Array.from(document.querySelectorAll('dd'),number)
     check(items.length===6&&items.reduce((a,b)=>a+b,0)===t.n,'distribution')
     check(items.slice(2).reduce((a,b)=>a+b,0)===t.both,'pairs')
    }
    sizes()
    n++
   }
  }
  return {n,links:Array.from(document.links,a=>a.getAttribute('href'))}
 },data)
 assert.equal(result.n,mode==='First'?3:9)
 for(const fn of result.links)assert.ok(path.basename(fn)===fn&&fs.statSync(path.join(loc,fn)).isFile())
 assert.deepEqual(errs,[])
 assert.deepEqual(seen,[target])
 console.log(w,result.n,'ok')
 await c.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await test(b,w)}).catch(e=>{console.error(e.stack.slice(0,780));process.exitCode=1})
