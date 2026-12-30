const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const {pathToFileURL}=require('node:url'),crypto=require('node:crypto')
const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const [digest,file,mode,location]=process.argv.slice(2)
assert(/^[0-9a-f]{64}$/.test(digest))
assert(['Discovery.html','FirstApprovals.html','Approvals.html','Fixture.html'].includes(file))
assert(['basic','shots','all'].includes(mode))
assert(['stage','live'].includes(location))
const live=path.resolve(__dirname,'../../../outputs/Pip-Day')
const dir=location==='live'?live:path.resolve(__dirname,'proof-'+digest.slice(0,12))
const doc=path.join(dir,file)
assert.equal(crypto.createHash('sha256').update(fs.readFileSync(doc)).digest('hex'),digest)
const uri=pathToFileURL(doc).href
const report={digest,file,location,mode,sizes:0,views:0,controls:0,variants:0,anchors:0,requests:0}
const errors=[]
const take=(page,w,tab)=>page.screenshot({path:path.join(__dirname,digest.slice(0,12)+'-'+location+'-'+w+'-'+tab+'.png'),fullPage:true})
async function examine(browser,width){
 const context=await browser.newContext({viewport:{width,height:width<500?844:1000},deviceScaleFactor:1})
 const page=await context.newPage()
 const seen=[]
 page.on('pageerror',e=>errors.push(e.message))
 page.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,238))})
 page.on('request',q=>seen.push(q.url()))
 await page.route(/^https?:/,route=>{errors.push('external resource');return route.abort()})
 await page.goto(uri)
 await page.evaluate(()=>document.fonts.ready)
 assert.deepEqual(errors.slice(0,3),[])
 assert.equal(await page.locator('#fixture').isVisible(),file==='Fixture.html')
 assert.equal(await page.locator('h1').count(),1)
 assert.equal(await page.locator('select').count(),4)
 assert.equal(await page.locator('#size').inputValue(),'82')
 await page.locator('#size').focus()
 for(const [key,expected] of [['Home','42'],['End','82']]){
  await page.keyboard.press(key)
  assert.equal(await page.locator('#size').inputValue(),expected)
  assert.equal(await page.locator('#calc .amber').textContent(),expected==='42'?'−0.306¢':'−0.026¢')
 }
 await page.locator('#files summary').focus()
 await page.keyboard.press('Enter')
 assert(await page.locator('#refs').isVisible())
 await page.keyboard.press('Space')
 assert(!await page.locator('#refs').isVisible())
 await page.locator('#setup').focus()
 await page.keyboard.press('End')
 assert.equal(await page.locator('#setup').inputValue(),'none')
 await page.keyboard.press('Home')
 assert.equal(await page.locator('#setup').inputValue(),'both')
 await page.evaluate(()=>{document.activeElement.blur();scrollTo(0,0)})
 if(mode==='shots'&&width!==320)await take(page,width,'results')
 const count=await page.evaluate(({thorough})=>{
   const ids=['set','subset','setup','delay'], obj=JSON.parse(document.getElementById('evidence').textContent)
   const get=id=>document.getElementById(id)
   const values=selector=>[...document.querySelectorAll(selector)].map(e=>+e.textContent.replace(/,/g,''))
   function need(v,what){if(!v)throw Error(innerWidth+' '+what)}
   function fit(){
    need(document.documentElement.scrollWidth<=innerWidth+1,'wide page')
    const bad=[...document.querySelectorAll('span,summary,.card,article,h1,h2,h3,nav,.picker,.pickers,.row,label,.item,details,.mid,footer,#refs a')].find(e=>e.offsetWidth&&e.clientWidth&&e.scrollWidth>e.clientWidth+2)
    need(!bad,'excess '+bad?.className+' '+bad?.textContent.slice(0,55))
    need(!/undefined|NaN|Infinity|(?:^|\s)null(?:$|\s)|\[object /i.test(document.body.innerText),'undefined metric')
    need(![...document.querySelectorAll('.bar i')].some(b=>!(parseFloat(b.style.width)>=0&&parseFloat(b.style.width)<=100.001)),'invalid bar')
   }
   for(const i of [...ids,'size'])need(get(i).labels.length===1,'missing label '+i)
   need(get('set').value===(obj.n?'fresh':'discovery'),'wrong default')
   const picked=()=>ids.map(i=>get(i).value)
   const initial=picked()
   let tests=0
   function apply(){
    get('set').dispatchEvent(new Event('change'))
    const [set,group,opt,lag]=picked()
    const s=set==='discovery'?obj.discovery.result:obj.fresh.total
    const details=[...document.querySelectorAll('details')]
    details.forEach(e=>e.open=true);fit();details.forEach(e=>e.open=false)
    tests++
    if(!s){need(!get('answer')&&get('story').innerText.includes('No released periods'),'missing');return}
    const h=s[lag],g=h[group],z=g[opt]
    const t=group==='first'?s.pools:group==='all'?s.approvals:s.approvals-s.pools
    need(values('.hero .item b').join()===[z.exact.over||0,z.exact.low||0,z.exact.unavailable||0].join(),'result breakdown')
    need(values('.steps .big strong')[0]===t,'group total')
    need(values('.steps .row b').join()===[z.input.screen||0,g.match.paired||0,g.quantity.same||0,t-(z.exact.unavailable||0)].join(),'stage counts')
    need(values('.storyGrid+.storyGrid .item b').join()===[z.gain.over||0,z.gain.low||0,z.gain.unmatched||0].join(),'chart overlap')
    need(values('.storyGrid+.storyGrid .row b').join()===[s.pools,s.approvals-s.pools,h.largest].join(),'reuse')
    need(get('answer').innerText.replace(/[\s,]/g,'')===(t===(z.exact.unavailable||0)?'—Nocomparison':(z.exact.over||0)+'/'+(t-(z.exact.unavailable||0))),'exact result')
    need(z.input.screen===undefined||z.input.screen<=t,'input limits')
   }
   apply()
   if(thorough){
    function walk(i){
     if(i===ids.length){apply();return}
     const sel=get(ids[i])
     for(const op of sel.options){sel.value=op.value;walk(i+1)}
    }
    walk(0)
   }else{
    for(const id of ids){
     const sel=get(id),first=sel.value
     for(const op of sel.options){sel.value=op.value;apply()}
     sel.value=first
    }
   }
   initial.forEach((x,i)=>get(ids[i]).value=x);apply()
   for(const a of document.querySelectorAll('a[href^="#"]'))need(get(a.getAttribute('href').slice(1)),'missing target')
   return [ids.length,tests,obj.links.length]
 },{thorough:mode==='all'})
 report.views+=count[1];report.controls+=count[0];report.variants+=count[1]
 const hrefs=await page.locator('a:not([href^="#"])').evaluateAll(els=>els.map(a=>a.getAttribute('href')))
 assert.equal(hrefs.length,count[2])
 for(const a of hrefs){
  assert(!a.includes(':')&&!a.startsWith('/'))
  assert(fs.statSync(path.resolve(live,decodeURIComponent(a))).isFile())
  report.anchors++
 }
 assert.deepEqual(seen,[uri])
 assert.deepEqual(errors.slice(0,3),[])
 await context.close()
 report.sizes++
}
withBrowser(async b=>{
 const sizes=mode==='all'?[1440,1200,1024,921,920,810,736,735,670,480,425,390,375,371,370,320,280]:[1440,390,320]
 for(const width of sizes)await examine(b,width)
 console.log(JSON.stringify(report))
}).catch(e=>{console.error(String(e.stack).slice(0,1024));process.exitCode=1})
