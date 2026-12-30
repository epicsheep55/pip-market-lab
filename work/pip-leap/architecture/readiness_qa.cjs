const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict')
const site=path.resolve('../../../outputs/Pip-Leap/Desk/Today.html')
const opt=process.argv[3],mock=process.argv[2]==='fixture'
const stage=/^n\d+-r\d+-r\d+-\d+$/.test(opt)
const raw=fs.readFileSync(stage?'desk/copies/'+opt+'.html':site,'utf8')
const samples=JSON.parse(fs.readFileSync('warmup/display-mock.json','utf8'))
for(const x of samples.blocks){
 const n=x.stats.whole.reviews||0
 x.risk={clear:n?1:0,both:n?2:0,deferred:n?3:0,market:n?1:0,total:n,link:'../Vetoes/Both/Vetoes.html'}
}
const fixture=JSON.stringify(samples)
const html=mock?raw.replace(/"readiness":(.*?),"rosterHash":/,()=>'"readiness":'+fixture+',"rosterHash":'):raw
const d=JSON.parse(html.split('id="payload" type="application/json">')[1].split('</script>')[0])
assert.ok(d.readiness)
async function screen(browser,width){
 const ctx=await browser.newContext({viewport:{width,height:850},offline:true,serviceWorkers:'block',locale:'en-US'})
 const page=await ctx.newPage(),errors=[],requests=[]
 page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>requests.push(r.url()))
 page.setDefaultTimeout(5000)
 await page.setContent(html)
 await page.evaluate(()=>document.fonts.ready)
 assert.deepEqual(errors,[])
 assert.equal(await page.locator('#historyPreview').isVisible(),true)
 assert.equal(await page.locator('#block option').count(),d.readiness.blocks.length)
 await page.locator('#locked details summary').click()
 for(const [i,x] of d.readiness.blocks.entries()){
    await page.selectOption('#block',String(i))
    const m=x.stats.whole
    assert.equal(await page.locator('#case strong').textContent(),(m.through_two_plus||0).toLocaleString('en-US')+' of '+(m.reviews||0).toLocaleString('en-US')+' review'+(m.reviews===1?'':'s'))
    const values=await page.locator('#gates b').allTextContents()
    assert.deepEqual(values,['rug','migrated','macro','chart','holder','two_plus'].map(k=>(m['through_'+k]||0).toLocaleString('en-US')))
    const anchors=await page.locator('.gLinks a').evaluateAll(links=>links.map(l=>l.getAttribute('href')))
    assert.equal(anchors.length,3)
    assert.equal(await page.locator('.riskNote').count(),x.risk?1:0)
    if(x.risk){
      const info=await page.locator('.riskNote').innerText()
      const count=k=>k.toLocaleString('en-US')
      assert.equal(x.risk.total,m.reviews||0)
      assert.ok(info.includes('Original votes'))
      assert.ok(info.includes(x.risk.total?count(x.risk.clear)+' of '+count(x.risk.total):'No verified'))
      assert.equal(await page.locator('.riskNote a').getAttribute('href'),x.risk.link)
      if(!mock){
       assert.ok(d.links[x.risk.link])
       assert.ok(fs.statSync(path.resolve(path.dirname(site),x.risk.link)).isFile())
      }
    }
    assert.equal(await page.locator('.routeNote').count(), x.route?1:0)
    if(x.route){
      assert.equal(x.route.yes,m.through_two_plus||0)
      const txt=await page.locator('.routeNote').innerText()
      assert.ok(txt.includes('Market strength'))
      assert.equal(await page.locator('.routeNote a').getAttribute('href'),x.route.link)
      if(!mock)assert.ok(fs.statSync(path.resolve(path.dirname(site),x.route.link)).isFile())
    }
    if(!mock)for(const href of anchors)assert.ok(fs.statSync(path.resolve(path.dirname(site),href)).isFile())
    const wrong=await page.evaluate(()=>[...document.querySelectorAll('#locked,#locked *,html,body')].filter(el=>el.clientWidth&&el.scrollWidth>el.clientWidth+2).map(x=>[x.tagName,x.className,x.id,x.scrollWidth,x.clientWidth]))
    assert.deepEqual(wrong,[])
    assert.ok(!/NaN|undefined|Infinity/.test(await page.locator('#locked').innerText()))
 }
 if(process.argv.includes('shots')&&[1366,390].includes(width))await page.locator('#locked').screenshot({path:'warmup/'+(mock?'mock':'published')+width+'.png'})
 assert.deepEqual(errors,[]);assert.equal(requests.length,0)
 console.log(width,'ok',d.readiness.blocks.length,'blocks')
 await ctx.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await screen(b,w)}).catch(e=>{console.error(e.stack.slice(0,560));process.exitCode=1})
