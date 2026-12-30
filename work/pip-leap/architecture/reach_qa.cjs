const {withBrowser}=require('../../pip-next-lab/lab.cjs');
const {pathToFileURL,fileURLToPath}=require('node:url');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const released=process.argv[2]==='published';
const url=pathToFileURL(path.resolve(released?'../../../outputs/Pip-Leap/Reach/Reach.html':'normal/preview/Reach.html')).href;
async function test(b,w){
 const ctx=await b.newContext({viewport:{width:w,height:w>700?965:836},offline:true,serviceWorkers:'block',locale:'en-US',timezoneId:'Asia/Jerusalem'});
 const p=await ctx.newPage(),errors=[],calls=[];
 p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,120))});
 p.on('pageerror',e=>errors.push(String(e).slice(0,180)));
 p.on('request',r=>calls.push(r.url()));
 p.setDefaultTimeout(8500);
 await p.goto(url);await p.evaluate(()=>document.fonts.ready);
 const check=async()=>{
  const errors2=await p.evaluate(()=>[...document.querySelectorAll('body,main,main section,article,button,nav a,dd,.stats>div,.matrix>div,.bar,.flow,.note,.meter,.coinRow,.choice')].filter(x=>x.clientWidth&&x.scrollWidth>x.clientWidth+2).map(x=>[x.className||x.id||x.tagName,x.clientWidth,x.scrollWidth]).slice(0,5));
  assert.deepEqual(errors2,[]);assert.deepEqual(errors,[]);
  assert.ok(!/NaN|undefined|Infinity/.test(await p.locator('body').innerText()));
  assert.equal(await p.locator('section:visible').count(),1);
 };
 const content=async id=>await p.locator('#'+id).innerText();
 const shot=async tag=>{if([1366,390].includes(w)&&!released)await p.screenshot({path:'normal/'+tag+w+'.png'})};
 await check();await shot('pools');
 for(const [k,n,x,y,u]of [['USDC',164,3,2,2],['WSOL',234,5,4,14],['all',398,8,6,16]]){
  await p.locator('#choice button[value="'+k+'"]').click();
  const results=await p.evaluate(()=>['total','liquid','locked','together'].map(id=>Number(document.getElementById(id).textContent)));
  assert.deepEqual(results,[n,x,y,0]);assert.equal(await p.locator('#marks span').count(),n);
  assert.equal(await p.locator('#marks .unknown').count(),u);
  assert.ok((await content('truth')).includes('$25,000'));await check();
 }
 for(const id of ['projects','reader','sources','pools']){
  await p.locator('nav a[href="#'+id+'"]').click();
  await p.locator('#'+id).waitFor({state:'visible'});await check();
  if(id==='projects'){
   await shot('project');
   for(let k of ['ORCA','RENDER','JTO','DRIFT','IO','HNT','MOBILE','KMNO']){
    await p.locator('#coins button[value="'+k+'"]').click();
    assert.equal(await content('ticker'),k);
    assert.equal(await p.locator('#bounds .track').count(),k==='KMNO'?0:2);
    if(k==='HNT')assert.equal(await p.locator('#bounds .inside').count(),2);
    if(k==='KMNO')assert.ok((await content('why')).includes('unknown'));await check();
    if(w<=960){await p.locator('#toList').click();assert.equal(await p.evaluate(()=>document.activeElement.value),k)}
   }
  }
 }
 const links=await p.evaluate(()=>Array.from(document.links).filter(x=>!x.hash).map(x=>x.href));
 if(released)for(let item of links)assert.ok(item.startsWith('file:')&&fs.existsSync(fileURLToPath(item)),item);
 assert.ok(calls.every(s=>s===url||s.startsWith('data:')));
 console.log(w,'8 projects + 3 groups passed');await ctx.close();
}
withBrowser(async b=>{for(const w of [1366,390,1000,768,560,320])await test(b,w)}).catch(e=>{console.log(String(e.stack).slice(0,670));process.exitCode=1})
