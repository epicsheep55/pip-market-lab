const {withBrowser}=require('../../pip-next-lab/lab.cjs');
const {pathToFileURL,fileURLToPath}=require('node:url');
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict');
const dest=path.resolve(process.argv[2]==='published'?'../../../outputs/Pip-Leap/Alternatives':'alternative-preview','Alternatives.html');
const url=pathToFileURL(dest).href;
async function check(b,w){
 const ctx=await b.newContext({viewport:{width:w,height:w<700?870:970},locale:'en-US',offline:true,serviceWorkers:'block'});
 const p=await ctx.newPage(),err=[],urls=[];
 p.on('pageerror',e=>err.push(e.message.slice(0,135)));p.on('console',e=>{if(e.type()==='error')err.push(e.text().slice(0,140))});
 p.on('request',r=>urls.push(r.url()));p.setDefaultTimeout(9500);
 await p.goto(url,{waitUntil:'load'});await p.evaluate(()=>document.fonts.ready);
 assert.deepEqual(err,[]);
 const fit=()=>p.evaluate(()=>{
   const all=[...document.querySelectorAll('.card,.bar,.panel,article span,#report div,h1,h2')].filter(x=>x.clientWidth&&x.scrollWidth>x.clientWidth+2);
   return document.body.scrollWidth<=document.body.clientWidth+1&&!all.length&&!/undefined|NaN|\[object Object\]/.test(document.body.innerText)
 });
 assert.ok(await fit());assert.equal(await p.locator('#cards article').count(),4);
 if([390,1366,320].includes(w))await p.screenshot({path:path.resolve('alt-top-'+w+'.png')});
 const result=await p.evaluate(()=>{
  let toggles=0;const $=id=>document.getElementById(id),D=JSON.parse($('data-set').textContent);
  function change(key,v){$(key).value=v;$(key).dispatchEvent(new Event('change'))}
  const seen=new Set();
  for(const group of ['mixed','ecosystem'])for(const period of ['same_',''])for(const cost of ['primary','fifty_bp','sol_stress','no_cost']){
    change('group',group);change('period',period);change('cost',cost);
    const d=D[period+group],a=d.cases[cost],s=a.day,m=a.month;
    if($('adverse').hidden!==(cost!=='sol_stress'))throw Error('fee caveat');
    if(document.body.scrollWidth>document.body.clientWidth+1||$('cursor').max!=d.days)throw Error('layout or dates');
    if(/NaN|undefined|\[object Object\]/.test(document.body.innerText))throw Error('text');
    for(const key of ['all','none','seven']){
     change('reference',key);
     const n=key==='none'?2:3;
     if($('graph').querySelectorAll('polyline').length!==n||$('report').children.length!==n+1)throw Error('series');
     for(const i of [1,Math.floor(d.days/2),d.days]){
       $('cursor').value=i;$('cursor').dispatchEvent(new Event('input'));
       const data=Array.from($('report').querySelectorAll('b')).slice(1);
       const cols=['quiet','filtered',key];
       if(data.some((e,j)=>e.textContent!=='$'+(a.marks[cols[j]][i-1]/1e6).toFixed(4)))throw Error('bad readout')
     }
     toggles++;
    }
    const vals=[...$('cards').querySelectorAll('b')].map(b=>b.title);
    if(!vals[1].includes((Math.abs(m.net)/1e6).toFixed(6))||!vals[2].includes((Math.abs(s.net)/1e6).toFixed(6)))throw Error('bad net');
    seen.add(group+period+cost);
  }
  $('reset').click();return {seen:seen.size,toggles}
 });

 assert.deepEqual(result,{seen:16,toggles:48});
 await p.click('#graph');assert.ok(Number(await p.inputValue('#cursor'))<400);
 await p.focus('#cursor');await p.keyboard.press('Home');assert.equal((await p.inputValue('#cursor')),'1');
 await p.selectOption('#cost','sol_stress');await p.selectOption('#group','ecosystem');await p.locator('summary').click();
 assert.ok(await fit());
 if([1366,390].includes(w))await p.locator('#compare').screenshot({path:path.resolve('alt-tables-'+w+'.png')});
 const links=await p.locator('.downloads a').evaluateAll(l=>l.map(a=>a.href));
 for(const link of links){const f=fileURLToPath(link);assert.equal(path.dirname(f),path.dirname(dest));assert.ok(fs.statSync(f).size>0)}
 assert.deepEqual(err,[]);assert.equal(links.length,6);assert.ok(urls.every(s=>s===url||s.startsWith('data:')));
 console.log(w,'OK',result.toggles,links.length,'files',urls.length,'requests');
 await ctx.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await check(b,w)}).catch(e=>{console.log(String(e.stack).slice(0,670));process.exitCode=1})
