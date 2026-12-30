'use strict';
// PIP-214. Shared checks for an offline browser and a saved, local report only.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict')
const {fileURLToPath,pathToFileURL}=require('node:url')
const {withBrowser}=require('../../../pip-next-lab/lab.cjs')
const lab=path.resolve(__dirname,'../..'),root=path.resolve(lab,'../..'),outputs=path.join(root,'outputs')
const sha=b=>crypto.createHash('sha256').update(b).digest('hex')
const confined=(p,d)=>{const rel=path.relative(d,p);return !!rel&&!rel.startsWith('..')&&!path.isAbsolute(rel)}
const digest=p=>sha(fs.readFileSync(p))
const source=path.join(__dirname,'REV5','Reference.json')
assert.equal(digest(source),'40bc54080f33c3d1c5718fe027cc95538bf173ffd0b221fae1fb25d0543ccf9c')
const truth=JSON.parse(fs.readFileSync(source,'utf8'))
function target(relative,pin){
 assert.match(relative,/^[\w.\/-]+$/);assert.match(pin,/^[a-f0-9]{64}$/)
 const p=path.resolve(root,relative)
 assert(fs.statSync(p).isFile()&&fs.realpathSync(p).toLowerCase()===p.toLowerCase())
 assert(p===path.join(outputs,'Pip-Strategies','Profit.html')||confined(p,lab),'unrecognized preview')
 assert(/\.html$/.test(p));assert.equal(digest(p),pin)
 const pageSource=fs.readFileSync(p,'utf8')
 assert(!/<(iframe|object|embed|form|base|video|audio)\b/i.test(pageSource))
 assert(!/<script[^>]*\bsrc\s*=/i.test(pageSource))
 assert(/content-security-policy/i.test(pageSource)&&/default-src 'none'/.test(pageSource.replaceAll('&#39;',"'")))
 return {p,href:pathToFileURL(p).href,pin}
}
async function local(browser,test,width,height,op,flags={}){
 const c=await browser.newContext({viewport:{width,height},offline:true,serviceWorkers:'block',acceptDownloads:false,ignoreHTTPSErrors:false,
 colorScheme:'dark',locale:'en-US',reducedMotion:flags.motion||'reduce',deviceScaleFactor:1,hasTouch:width<530})
 const errors=[],tried=[]
 try{
  const page=await c.newPage();page.setDefaultTimeout(4500)
  page.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,148))})
  page.on('pageerror',e=>errors.push(e.message.slice(0,148)))
  page.on('request',r=>{if(r.url().split('#')[0]!==test.href&&!r.url().startsWith('data:'))tried.push(r.resourceType())})
  page.on('websocket',()=>tried.push('websocket'))
  page.on('popup',x=>{tried.push('popup');x.close()})
  page.on('download',x=>{tried.push('download');x.cancel()})
  page.on('dialog',x=>{tried.push('dialog');x.dismiss()})
  await c.route('**/*',route=>route.request().url().split('#')[0]===test.href?route.continue():route.abort())
  await page.goto(test.href,{waitUntil:'load'})
  await page.evaluate(()=>document.fonts.ready)
  const data=await op(page)
  assert.equal(digest(test.p),test.pin)
  assert.deepEqual(errors,[]);assert.deepEqual(tried,[])
  return data
 }finally{await c.close()}
}
async function links(page,test){
 const tags=await page.evaluate(()=>Array.from(document.links,a=>({href:a.href,label:(a.textContent||'').trim()||a.getAttribute('aria-label')||''})))
 const keys=[]
 for(const q of tags){
  const u=new URL(q.href)
  assert(q.label&&u.protocol==='file:'&&!u.hostname&&!u.search,'external, blank or ambiguous link')
  const p=fileURLToPath(u)
  assert(confined(p,root)&&fs.statSync(p).isFile()&&fs.realpathSync(p).toLowerCase()===p.toLowerCase(),'missing destination '+q.label)
  const hash=decodeURIComponent(u.hash.slice(1))
  if(p===test.p&&hash)assert(await page.evaluate(s=>!!document.getElementById(s),hash),'missing #'+hash)
  keys.push({label:q.label,path:path.relative(root,p).replaceAll('\\','/'),hash,sha256:digest(p)})
 }
 return keys
}
async function measures(page){
 return page.evaluate(()=>{
  const issues=[],w=document.documentElement.clientWidth
  if(document.documentElement.scrollWidth>w+1)issues.push(['document',w,document.documentElement.scrollWidth])
  const all=[...document.querySelectorAll('body *')]
  const isSeen=e=>e.getClientRects().length&&!e.closest('[hidden]')&&getComputedStyle(e).visibility!=='hidden'
  const name=e=>e.id||e.className?.baseVal||String(e.className||'')||e.tagName
  const visible=all.filter(isSeen)
  const zone=e=>{for(let a=e;a&&a!==document.body;a=a.parentElement)if(['auto','scroll'].includes(getComputedStyle(a).overflowX)&&a.scrollWidth>a.clientWidth+1)return true;return false}
  const dup=new Set(),hot=[]
  for(const e of all.filter(e=>e.id)){if(dup.has(e.id))issues.push(['duplicate id',e.id]);dup.add(e.id)}
  for(const e of visible){
   const cs=getComputedStyle(e),r=e.getBoundingClientRect()
   const control=e.matches('button,input,select,a[href],summary,[role=button],[role=tab],textarea')
   const text=[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim())
   if(cs.clipPath==='inset(50%)'||cs.clip==='rect(0px, 0px, 0px, 0px)'||e.closest('svg')||r.width<=1||r.height<=1)continue
   if((text||control)&&!zone(e)&&(r.left< -1.15||r.right>w+1.15))issues.push(['offscreen',name(e),Math.round(r.left),Math.round(r.right)])
   if((text||control)&&e.clientWidth&&e.scrollWidth>e.clientWidth+2&&['hidden','clip'].includes(cs.overflowX))issues.push(['text cutoff',name(e),e.clientWidth,e.scrollWidth])
   if((text||control)&&e.clientHeight&&e.scrollHeight>e.clientHeight+2&&['hidden','clip'].includes(cs.overflowY))issues.push(['height cutoff',name(e)])
   if(control){
    const text=(e.getAttribute('aria-label')||e.textContent||e.labels?.[0]?.textContent||e.getAttribute('title')||e.getAttribute('aria-labelledby')||'').trim()
    if(!text)issues.push(['unnamed',name(e)])
    hot.push([name(e),Math.round(r.width),Math.round(r.height)])
   }
  }
  return {width:w,height:document.documentElement.scrollHeight,visible:visible.length,controls:hot.length,issues,hot}
 })
}
async function keyboard(page,limit=120){
 await page.evaluate(()=>{document.activeElement?.blur();window.scrollTo(0,0)})
 const seen=new Set(),record=[]
 for(let i=0;i<limit;i++){
  await page.keyboard.press('Tab')
  const x=await page.evaluate(()=>{
   const a=document.activeElement
   if(!a||a===document.body)return null
   const r=a.getBoundingClientRect(),s=getComputedStyle(a)
   const x=Math.max(0,Math.min(innerWidth-1,r.left+r.width/2)),y=Math.max(0,Math.min(innerHeight-1,r.top+r.height/2))
   const hit=document.elementFromPoint(x,y)
   return {index:[...document.querySelectorAll('body *')].indexOf(a),tag:a.tagName,id:a.id,label:(a.getAttribute('aria-label')||a.innerText||'').trim().slice(0,85),
    focusVisible:a.matches(':focus-visible'),outline:s.outlineStyle!=='none'&&parseFloat(s.outlineWidth)>0,boxShadow:s.boxShadow!=='none',visible:r.bottom>0&&r.top<innerHeight&&r.right>0&&r.left<innerWidth,
    centered:!!hit&&(hit===a||a.contains(hit))}
  })
  if(!x){if(record.length)break;continue}
  if(seen.has(x.index))break
  record.push(x);seen.add(x.index)
 }
 assert(record.length>0&&record.length<limit)
 return record
}
module.exports={assert,fs,path,sha,digest,truth,source,target,local,withBrowser,links,measures,keyboard}
