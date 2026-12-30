const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict')
const key=process.argv[2],published=process.argv.includes('published')
assert.ok(/^(fixture[0-4]|First|Both)$/.test(key))
const root=path.resolve(published?'../../../outputs/Pip-Leap/Shared':'shared',key)
const html=fs.readFileSync(path.join(root,'Shared.html'),'utf8')
const state=JSON.parse(fs.readFileSync(path.join(root,'Summary.json'),'utf8'))
async function screen(b,w){
 const c=await b.newContext({viewport:{width:w,height:960},offline:true,serviceWorkers:'block',locale:'en-US'})
 const p=await c.newPage(),requests=[],errors=[]
 p.on('pageerror',e=>errors.push(e.message));p.on('request',r=>requests.push(r.url()))
 p.setDefaultTimeout(5000)
 await p.setContent(html)
 await p.evaluate(()=>document.fonts.ready)
 assert.deepEqual(errors,[])
 const links=await p.locator('a').evaluateAll(ls=>ls.map(e=>e.getAttribute('href')))
 assert.equal(links.length,key.startsWith('fixture')?0:5)
 for(const h of links)assert.ok(!h.includes('/')&&fs.statSync(path.join(root,h)).isFile())
 if(process.argv.includes('shots')&&[1366,390].includes(w)){
   await p.screenshot({path:'shared/'+key+'-'+w+'.png',fullPage:true})
 }
 await p.locator('summary').click()
 await p.selectOption('#threshold','11')
 await p.selectOption('#gate','fractional')
 await p.selectOption('#cost','50')
 const count=await p.evaluate(()=>{
   const by=id=>document.getElementById(id)
   const data=JSON.parse(by('payload').textContent)
   const check=(v,k)=>{if(!v)throw new Error(k)}
   let count=0,seen=0
   for(const choice of data.cases){
     const target=document.querySelector('[data-tag="'+choice.period+'"]');target.click()
     for(const [key,val] of [['gate',choice.minimum],['cost',String(choice.bps)],['threshold',String(choice.floor)]]){
      const e=by(key);e.value=val;e.dispatchEvent(new Event('change'))
     }
     check(target.getAttribute('aria-pressed')==='true','period')
     const all=data.observations[choice.period]
     check(by('entered').textContent===(choice.flags?choice.opened+' / '+choice.flags:'—'),'opened')
     check(by('wins').textContent===(choice.settled?choice.positive+' / '+choice.settled:'—'),'wins')
     check(by('finish').textContent===(choice.cash==null?'Unknown':'$'+(choice.cash/1e6).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:6})),'balance')
     check(by('prev').disabled,'should reset')
     let offset=0
     do{
       if(offset)by('next').click()
       const page=[...document.querySelectorAll('#records .event')]
       check(page.length===Math.min(8,all.length-offset),'page count')
       page.forEach((e,i)=>{
        check(e.textContent.includes(all[offset+i].symbol),'symbol')
        check(e.textContent.includes(all[offset+i].yes+'/12'),'yes')
        check(e.children.length===5 && !/NaN|undefined|Infinity|null/.test(e.textContent),'content')
        seen++
       })
       offset+=page.length
       count++
       check(by('next').disabled===(offset>=all.length),'last page')
       if(offset<=8||offset===all.length){
         const over=[...document.querySelectorAll('main *:not(option)')].filter(e=>e.clientWidth>0&&e.scrollWidth>e.clientWidth+2)
         check(over.length===0,over.slice(0,3).map(e=>[e.id,e.className,e.tagName,e.clientWidth,e.scrollWidth]).join('/'))
         check(document.documentElement.scrollWidth<=innerWidth+1,'window overflow')
       }
     }while(offset<all.length&&count<2400)
     check(offset===all.length,'limit')
     const baseline=data.cases.find(y=>y.period===choice.period&&y.minimum===choice.minimum&&y.floor===choice.floor&&y.bps===20)
     const idx=choice.events.findIndex((row,i)=>(row.size==null)!==(baseline.events[i].size==null))
     check(by('locate').hidden===(idx<0),'divergence')
     if(idx>=0){
       by('locate').click()
       check(document.activeElement.className==='event' && document.activeElement.textContent.includes(all[idx].symbol),'focus')
       by('periods').querySelector('[aria-pressed=true]').click()
       for(let j=0;j<25&&!by('next').disabled;j++)by('next').click()
     }
     if(all.length>8){by('prev').click();check(!by('next').disabled,'previous page')}
   }
   check(seen===data.verified_events,'every event')
   return [count,seen]
 })
 assert.deepEqual(errors,[]);assert.deepEqual(requests,[])
 assert.equal(count[1],state.verified_events)
 console.log(w,count[0],'pages',count[1],'records')
 await c.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await screen(b,w)}).catch(e=>{console.error(e.stack.slice(0,530));process.exitCode=1})
