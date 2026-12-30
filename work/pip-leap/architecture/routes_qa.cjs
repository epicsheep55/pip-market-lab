const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict'),{pathToFileURL}=require('node:url')
const mode=process.argv[2],live=process.argv.includes('published')
assert.ok(['First','Both'].includes(mode))
const loc=live?path.resolve('../../../outputs/Pip-Leap/Routes',mode):path.resolve('route_review',mode)
const doc=JSON.parse(fs.readFileSync(path.join(loc,'Review.json'),'utf8'))
const url=pathToFileURL(path.join(loc,'Routes.html')).href
async function test(b,w){
const c=await b.newContext({viewport:{width:w,height:w<700?860:1090},offline:true,locale:'en-US',serviceWorkers:'block'})
const p=await c.newPage(),errors=[],requests=[]
p.on('pageerror',e=>errors.push(e.message))
p.on('console',e=>{if(e.type()==='error')errors.push(e.text().slice(0,140))})
p.on('request',r=>requests.push(r.url()))
p.setDefaultTimeout(9000)
await p.goto(url,{waitUntil:'load'})
await p.evaluate(()=>document.fonts.ready)
assert.deepEqual(errors,[])
if(process.argv.includes('shots')&&[390,1366].includes(w))await p.screenshot({path:path.resolve('route_review/'+mode+'-'+w+'.png')})
let done=await p.evaluate(arr=>{
 const get=k=>document.getElementById(k),num=e=>Number(e.textContent.replaceAll(',',''))
 const ck=(v,s)=>{if(!v)throw Error(s)}
 const modes=['aligned','comparison','smart_flow','all']
 let total=0,toggles=0
 ck(get('period').selectedIndex===arr.length-1,'selected')
 for(const [i,a] of arr.entries()){
  get('period').value=String(i);get('period').dispatchEvent(new Event('change'))
  for(const key of modes){
   const b=document.querySelector('[data-mode="'+key+'"]')
   b.click()
   const sub=a.intersection.groups[key]
   const expected=sub?sub.reviews:(key==='all'?a.base.total:(a.base.groups.counts.all.pair?.checks||0))
   ck(get('after').hidden===!sub,'followup')
   ck(num(get('number'))===expected,'expected '+expected)
   ck(b.getAttribute('aria-pressed')==='true'&&document.querySelectorAll('[data-mode][aria-pressed="true"]').length===1,'selection')
   document.querySelectorAll('details').forEach(x=>x.open=true)
   let v=0
   for(const btn of get('reasons').children){
    btn.click()
    ck(btn.getAttribute('aria-pressed')==='true'&&get('selection').textContent.includes(btn.querySelector('span').textContent),'item')
    v+=num(btn.querySelector('strong'))
    toggles++
   }
   ck(v===expected,'group counts')
   ck(num(get('audit').lastElementChild.querySelector('strong'))===expected,'total')
   ck(document.documentElement.scrollWidth<=innerWidth,'page width')
   ck(!/NaN|undefined|Infinity|\bnull\b/.test(document.body.innerText),'number format')
   for(const el of document.querySelectorAll('header,.panel,.cols,.tile,button,.keyRow,#selection,.rowPick b,.rowPick span,.rowPick strong,details,summary,select,p,footer')){
     ck(!el.clientWidth||el.scrollWidth<=el.clientWidth+2,'width '+el.tagName+' '+el.className+' '+el.textContent.slice(0,45))
   }
   total++
  }
 }
 return {total,toggles,links:[...document.links].map(a=>a.getAttribute('href'))}
},doc)
assert.equal(done.total,4*doc.length)
assert.equal(done.links.length,4)
for(const k of done.links)assert.ok(path.basename(k)===k&&fs.statSync(path.join(loc,k)).isFile())
assert.equal(requests.length,1);assert.deepEqual(errors,[])
console.log(w,'ok',done.total,done.toggles)
await c.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await test(b,w)}).catch(e=>{console.error(e.stack.slice(0,620));process.exitCode=1})
