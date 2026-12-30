const {withBrowser}=require('../../pip-next-lab/lab.cjs');
const {pathToFileURL,fileURLToPath}=require('node:url');
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict');
const dest=path.resolve(process.argv[2]==='published'?'../../../outputs/Pip-Leap/Costs':'room/preview','Costs.html');
const url=pathToFileURL(dest).href;
async function check(b,w){
 const ctx=await b.newContext({viewport:{width:w,height:w<700?870:970},locale:'en-US',offline:true,serviceWorkers:'block'});
 const p=await ctx.newPage(),err=[],urls=[];
 p.on('pageerror',e=>err.push(e.message.slice(0,135)));p.on('console',e=>{if(e.type()==='error')err.push(e.text().slice(0,140))});
 p.on('request',r=>urls.push(r.url()));p.setDefaultTimeout(9500);
 await p.goto(url,{waitUntil:'load'});await p.evaluate(()=>document.fonts.ready);
 assert.deepEqual(err,[]);
 const fit=()=>p.evaluate(()=>{
   const all=[...document.querySelectorAll('.pick,.adjust,.metric,.panel,#headline,#room,h1,h2')].filter(x=>x.clientWidth&&x.scrollWidth>x.clientWidth+2);
   return document.body.scrollWidth<=document.body.clientWidth+1&&!all.length&&!/undefined|NaN|\[object Object\]/.test(document.body.innerText)
 });
 assert.ok(await fit());assert.equal(await p.locator('#picks button').count(),4);
 if([320,390,1366].includes(w))await p.screenshot({path:path.resolve('cost-top-'+w+'.png')});
 assert.equal(await p.locator('#badge').textContent(),'Opening stop');
 const count=await p.evaluate(()=>{
  const $=id=>document.getElementById(id),rows=JSON.parse($('events').textContent);
  const set=(id,v)=>{$(id).value=v;$(id).dispatchEvent(new Event($(id).tagName==='INPUT'?'input':'change'))};
  let count=0;
  for(let idx=0;idx<rows.length;idx++){
   set('example',idx);
   const record=rows[idx];if(!$('editState').textContent.includes('Historical screen'))throw Error('example load');
   if(!$('stamp').textContent.startsWith(record.symbol))throw Error('wrong review');
   if(($('badge').textContent==='Opening stop')!==(record.state==='stop'))throw Error('opening stop');
   const controls=['both','token','bridge','reuse'];
   for(const key of controls){
    $('picks').querySelector('[data-purchase="'+key+'"]').click();
    if($('opening').value!==key||$('picks').querySelectorAll('[aria-pressed="true"]').length!==1)throw Error('choice');
    if(key!=='both'&&$('badge').textContent!=='Unverified')throw Error('account state');
    set('move',-1500);if(!$('returnValue').textContent.includes('−$'))throw Error('loss');
    set('move',3000);set('move',70);
    if(document.body.scrollWidth>document.body.clientWidth+1||/NaN|undefined|\[object Object\]/.test(document.body.innerText))throw Error('layout');
    count++;
   }
   set('sol',15000);
   if($('badge').textContent!=='Reserve limit'||$('returnValue').querySelector('strong'))throw Error('empty output');
   $('restore').click();
   if($('sol').value!=='6129'||$('move').value!=='70'||$('opening').value!=='both')throw Error('restore');
  }
  return count
 });
 assert.equal(count,28);
 assert.ok(await fit());
 await p.selectOption('#plan','820000');await p.selectOption('#opening','reuse');await p.locator('summary').click();
 assert.ok(await fit());
 if([1366,390].includes(w))await p.locator('#return').screenshot({path:path.resolve('cost-break-'+w+'.png')});
 await p.locator('#sol').focus();await p.keyboard.press('End');assert.equal(await p.locator('#badge').textContent(),'Reserve limit');
 await p.locator('#restore').click();assert.ok(await fit());
 const links=await p.locator('.downloads a').evaluateAll(l=>l.map(a=>a.href));
 for(const link of links){const f=fileURLToPath(link);assert.equal(path.dirname(f),path.dirname(dest));assert.ok(fs.statSync(f).size>0)}
 assert.deepEqual(err,[]);assert.equal(links.length,6);assert.ok(urls.every(s=>s===url||s.startsWith('data:')));
 console.log(w,'OK',count,links.length,'files',urls.length,'requests');
 await ctx.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await check(b,w)}).catch(e=>{console.log(String(e.stack).slice(0,670));process.exitCode=1})
