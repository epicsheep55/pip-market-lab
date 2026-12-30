const {withBrowser}=require('../../pip-next-lab/lab.cjs');
const {pathToFileURL,fileURLToPath}=require('node:url');
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict');
const kind=process.argv[2],shots=process.argv.includes('shots')
assert.ok(/^(mixed|sparse|published|[0-9]{1,2})$/.test(kind));
const dest=path.resolve(kind==='published'?'../../../outputs/Pip-Leap/Repeats':'repeats/preview-'+kind,'Repeats.html');
const url=pathToFileURL(dest).href;
async function check(b,w){
 const ctx=await b.newContext({viewport:{width:w,height:w<700?880:960},locale:'en-US',offline:true,serviceWorkers:'block'});
 const p=await ctx.newPage(),err=[],urls=[];
 p.on('pageerror',e=>err.push(e.message.slice(0,135)));p.on('console',e=>{if(e.type()==='error')err.push(e.text().slice(0,140))});
 p.on('request',r=>urls.push(r.url()));p.setDefaultTimeout(8000)
 await p.goto(url,{waitUntil:'load'});await p.evaluate(()=>document.fonts.ready)
 assert.deepEqual(err,[])
 const input=await p.evaluate(()=>JSON.parse(document.getElementById('input').textContent))
 const n=input.model.last-8
 assert.equal(await p.locator('#calendar button').count(),n)
 const fit=async()=>assert.deepEqual(await p.evaluate(()=>Array.from(document.querySelectorAll('html,body,.wrap,.kpis,.panel,.pair,.card,.report,td,button,select,.metric,#calendar,#inside')).filter(n=>n.clientWidth>0&&n.scrollWidth>n.clientWidth+2).map(n=>[n.tagName,n.className,n.clientWidth,n.scrollWidth])),[])
 await fit()
 if(shots&&[1366,390].includes(w)){
   const snap=async k=>p.screenshot({path:path.resolve('repeats',kind+w+k+'.png')})
   await snap('main');await p.locator('#starts').evaluate(x=>x.scrollIntoView());await snap('pick')
   await p.locator('#control').evaluate(x=>x.scrollIntoView());await snap('compare')
 }
 const results=await p.evaluate(()=>{
   const $=k=>document.getElementById(k),z=JSON.parse($('input').textContent).model
   const set=(k,v)=>{$(k).value=v;$(k).dispatchEvent(new Event('change'))}
   let seen=0,missing=0
   for(const o of $('mode').options){
      set('mode',o.value)
      const enabled=Array.from($('calendar').children).filter(x=>!x.disabled)
      if(enabled.length===0){
        if(!$('inside').hidden||!$('next').disabled||!$('prev').disabled)throw Error('empty filter')
        missing++
      }
      for(let j=0;j<enabled.length;j++){
        const v=enabled[j]
        v.click()
        if(v.getAttribute('aria-pressed')!=='true')throw Error('click')
        const g=z.outcomes.find(p=>p.start===Number(v.dataset.time))
        if(g.rows.length&&!$('inside').hidden&&$('ledger').children.length!==g.rows.length)throw Error('rows')
        if(Boolean(g.rows.length)===$('inside').hidden)throw Error('visibility')
        if($('prev').disabled!==(j===0)||$('next').disabled!==(j+1===enabled.length))throw Error('bounds')
        if(j===0&&enabled.length>1){
           $('next').click()
           if(enabled[1].getAttribute('aria-pressed')!=='true')throw Error('next')
           $('prev').click()
           if(v.getAttribute('aria-pressed')!=='true')throw Error('prev')
        }
        seen++
      }
   }
   for(const b of $('base').options){
     set('base',b.value)
     if(!$('mute').textContent.includes(b.value))throw Error('base')
   }
   set('mode','any')
   if(/\b(NaN|undefined|null|Infinity)\b/.test(document.body.innerText))throw Error('value')
   return [seen,missing]
 })
 await p.locator('details summary').first().click();await p.locator('details summary').last().click();await fit()
 const links=await p.locator('a.report').evaluateAll(l=>l.map(a=>a.href))
 for(const link of links){const f=fileURLToPath(link);assert.equal(path.dirname(f),path.dirname(dest));assert.ok(fs.statSync(f).size>0)}
 assert.deepEqual(err,[]);assert.equal(links.length,6);assert.ok(urls.every(s=>s===url||s.startsWith('data:')))
 console.log(w,'OK',...results,links.length,'files',urls.length,'requests')
 await ctx.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await check(b,w)}).catch(e=>{console.log(String(e.stack).slice(0,670));process.exitCode=1})
