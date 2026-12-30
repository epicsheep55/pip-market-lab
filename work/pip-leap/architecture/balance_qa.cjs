const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict')
const job=process.argv[2],shots=process.argv.includes('shots')
assert.ok(/^(fixture[0-3]|stage-[3-9]|published)$/.test(job))
const root=path.resolve(job==='published'?'../../../outputs/Pip-Leap/Balance':'attribution/'+job)
const html=fs.readFileSync(path.join(root,'Balance.html'),'utf8')
const data=JSON.parse(fs.readFileSync(path.join(root,'Balances.json'),'utf8'))
async function screen(browser,w){
 const ctx=await browser.newContext({viewport:{width:w,height:w<500?840:988},offline:true,serviceWorkers:'block',locale:'en-US'})
 const page=await ctx.newPage(),requests=[],errors=[]
 page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>requests.push(r.url()))
 page.setDefaultTimeout(6000)
 await page.setContent(html)
 await page.evaluate(()=>document.fonts.ready)
 assert.deepEqual(errors,[])
 const links=await page.locator('a').evaluateAll(ls=>ls.map(x=>x.getAttribute('href')))
 assert.equal(links.length,job.startsWith('fixture')?0:4)
 for(const l of links)assert.ok(!l.includes('/')&&fs.statSync(path.join(root,l)).isFile())
 assert.equal(await page.locator('#clock button').count(),7)
 assert.equal(await page.locator('#clock button:disabled').count(),9-data.through)
 assert.equal(await page.locator('#map button').count(),6)
 await page.locator('details summary').click()
 await page.selectOption('#scope','reset')
 await page.locator('#clock button').first().click()
 await page.locator('#map button').nth(4).click()
 assert.equal(await page.locator('#token').inputValue(),'PYTH')
 assert.equal(await page.locator('#path').inputValue(),'direct')
 const n=await page.evaluate(z=>{
   const field=id=>document.getElementById(id),diff=x=>{if(!x)throw new Error('display mismatch')}
   const match=(fieldname,n)=>{
    const [a,b]=String(n).split('/').map(Number),x=a/(b||1)/10000
    const f=field(fieldname).textContent
    if(x===0)diff(f==='0¢')
    else{
      diff((x<0?'−':'+')===f[0]&&f.endsWith('¢'))
      if(Math.abs(x)<.001)diff(f.includes('<0.001'))
      else diff(Math.abs(Number(f.slice(1,-1))-Math.abs(x))<.000501)
    }
   }
   let checked=0
   for(const scope of ['reset','carry'])for(const group of z[scope].paths){
     for(const [name,value]of Object.entries({scope,token:group.asset,path:group.style,setup:group.option})){
       const e=field(name);e.value=value;e.dispatchEvent(new Event('change'))
     }
     const rowButtons=[...document.querySelectorAll('#clock button')]
     for(const [j,row] of group.rows.entries()){
       rowButtons[j].click()
       diff(rowButtons[j].getAttribute('aria-pressed')==='true')
       diff(field('detail').hidden===!row.delta)
       diff(field('span').textContent.startsWith(row.asset+' · '))
       if(row.delta){
         for(const key of ['idle','change','relative'])match(key,row.delta[key])
         diff(field('flows').children.length===4)
         diff(field('display').children.length===4)
       }else diff(field('relative').textContent==='—'&&field('display').children.length===0)
       diff(document.querySelectorAll('#map button[aria-pressed=true]').length===1)
       diff(!/NaN|undefined|Infinity|null/.test(document.querySelector('main').textContent))
       if(document.documentElement.scrollWidth>innerWidth+1)throw new Error('window overflow')
       const bad=[...document.querySelectorAll('main *:not(option)')].find(e=>e.clientWidth>0&&e.scrollWidth>e.clientWidth+2)
       if(bad)throw new Error('overflow '+bad.tagName+'/'+bad.id+' '+bad.className)
       checked++
     }
   }
   return checked
 },data)
 assert.equal(n,24*(data.through-2))
 assert.deepEqual(errors,[]);assert.deepEqual(requests,[])
 if(shots&&[1366,390].includes(w)){
   await page.locator('details summary').click()
   await page.locator('#map button').nth(1).click()
   await page.selectOption('#scope','reset')
   await page.selectOption('#setup','reuse')
   await page.locator('#clock button').first().click()
   await page.screenshot({fullPage:true,path:'attribution/'+job+'-'+w+'.png'})
 }
 console.log(w,n,'ok')
 await ctx.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await screen(b,w)}).catch(e=>{console.error(e.stack.slice(0,640));process.exitCode=1})
