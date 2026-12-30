const {withBrowser}=require('../../pip-next-lab/lab.cjs');
const {pathToFileURL,fileURLToPath}=require('node:url');
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict');
const kind=process.argv[2],shots=process.argv.includes('shots')
assert.ok(['mixed','empty','1','6','18','36','published'].includes(kind));
const dest=path.resolve(kind==='published'?'../../../outputs/Pip-Leap/Ticks':'tick/edition-'+kind,'Tick.html');
const url=pathToFileURL(dest).href;
async function check(b,w){
 const ctx=await b.newContext({viewport:{width:w,height:w<700?880:960},locale:'en-US',offline:true,serviceWorkers:'block'});
 const p=await ctx.newPage(),err=[],urls=[];
 p.on('pageerror',e=>err.push(e.message.slice(0,135)));p.on('console',e=>{if(e.type()==='error')err.push(e.text().slice(0,140))});
 p.on('request',r=>urls.push(r.url()));p.setDefaultTimeout(8000)
 await p.goto(url,{waitUntil:'load'});await p.evaluate(()=>document.fonts.ready)
 assert.deepEqual(err,[])
 const n=await p.evaluate(()=>JSON.parse(document.getElementById('input').textContent).d.n)
 assert.equal(n,['mixed','empty','published'].includes(kind)?36:Number(kind))
 assert.equal(await p.locator('#timeline .cell').count(),n)
 const validate=async()=>assert.deepEqual(await p.evaluate(()=>{
 const all=Array.from(document.querySelectorAll('body,main,.wrap,.panel,.vrow,.vrow>div,.metric,.card,.metric b,.label,h1,.note,#timeline'))
 return all.filter(x=>x.clientWidth>0&&x.scrollWidth>x.clientWidth+2).map(x=>[x.tagName,x.className,x.id,x.clientWidth,x.scrollWidth])
 }),[])
 await validate();
 if(shots&&[1366,390].includes(w)){
   const snap=async k=>p.screenshot({path:path.resolve('tick',kind+w+k+'.png')})
   await snap('main');await p.locator('#score').evaluate(x=>x.scrollIntoView());await snap('coin')
   await p.locator('#delay').evaluate(x=>x.scrollIntoView());await snap('clock')
 }
 await p.locator('details summary').last().click();await validate()
 const res=await p.evaluate((deep)=>{
 const $=k=>document.getElementById(k),d=JSON.parse($('input').textContent).d
 let hits=0,empty=0,leadSeen=0;
 const request=(k,v)=>{$(k).value=v;$(k).dispatchEvent(new Event('change'))}
 for(const group of Array.from($('group').options).map(x=>x.value)){
   request('group',group)
   for(const model of ['last','daily','linked']){
     request('scenario',model)
     const sub=d.cohorts[group][model]
     if($('figs').children.length!==4)throw Error('cards')
     const slots=Array.from($('timeline').children)
     for(const [i,btn] of slots.entries()){
       if(!deep&&![0,slots.length-1].includes(i))continue
       btn.click()
       const a=sub.by_slot[i]
       if(btn.getAttribute('aria-pressed')!=='true')throw Error('invalid button state')
       if($('inspector').hidden!==(a.total===0))throw Error('visibility')
       if(a.total===0){empty++;continue}
       if(a.total!==$('choice').options.length)throw Error('cohort count')
       if(a.changed>0&&!btn.classList.contains('bad'))throw Error('background')
       if($('votes').children.length!==14)throw Error('voter count')
       if(a.total>1){
          $('next').click();if($('choice').selectedIndex!==1)throw Error('next')
          $('prev').click();if($('choice').selectedIndex!==0)throw Error('prev')
          request('choice',String(a.total-1));if(!$('next').disabled)throw Error('last')
       }
       hits+=a.total
     }
   }
 }
 $('reset').click()
 if($('group').value!=='flags'||$('scenario').value!=='linked')throw Error('reset')
 if($('lead').options.length!==d.n)throw Error('delayed starts')
 for(let i=0;i<d.n;i++){
   request('lead',String(i))
   if($('leadDetails').children.length){leadSeen++;if($('leadDetails').children.length!==6)throw Error('mark count')}
 }
 const label=document.body.innerText
 if(/NaN|undefined|Infinity|\[object Object\]|\bnull\b/.test(label))throw Error('display')
 return {hits,empty,leadSeen}
 },w===1366||w===320)
 await validate()
 const links=await p.locator('.downloads a').evaluateAll(l=>l.map(a=>a.href));
 for(const link of links){const f=fileURLToPath(link);assert.equal(path.dirname(f),path.dirname(dest));assert.ok(fs.statSync(f).size>0)}
 assert.deepEqual(err,[]);assert.equal(links.length,6);assert.ok(urls.every(s=>s===url||s.startsWith('data:')))
 console.log(w,'OK',res.hits,res.empty,res.leadSeen,links.length,'files',urls.length,'requests');
 await ctx.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await check(b,w)}).catch(e=>{console.log(String(e.stack).slice(0,670));process.exitCode=1})
