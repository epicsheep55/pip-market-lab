const {withBrowser}=require('../../pip-next-lab/lab.cjs');
const {pathToFileURL,fileURLToPath}=require('node:url');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const released=process.argv[2]==='published';
const url=pathToFileURL(path.resolve(released?'../../../outputs/Pip-Leap/Carry/Carry.html':'carrying/preview/Carry.html')).href;
async function test(b,w){
 const ctx=await b.newContext({viewport:{width:w,height:w>700?954:836},offline:true,serviceWorkers:'block',locale:'en-US',timezoneId:'Asia/Jerusalem'});
 const p=await ctx.newPage(),errors=[],calls=[];
 p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,120))});
 p.on('pageerror',e=>errors.push(String(e).slice(0,180)));
 p.on('request',r=>calls.push(r.url()));
 p.setDefaultTimeout(9000);
 await p.goto(url);await p.evaluate(()=>document.fonts.ready);
 const check=async()=>{
  const overflow=await p.evaluate(()=>[...document.querySelectorAll('body,main,main section,article,button,nav a,dd,.stats>div,.matrix>div,.bar,.flow,.note,.meter')].filter(x=>x.clientWidth&&x.scrollWidth>x.clientWidth+2).map(x=>[x.className||x.id||x.tagName,x.clientWidth,x.scrollWidth]).slice(0,5));
  assert.deepEqual(overflow,[]);assert.deepEqual(errors,[]);
 };
 await check();
 const content=async id=>await p.locator('#'+id).innerText();
 assert.equal(await content('total'),'$7.28');
 assert.equal(await content('delta'),'−$1.0046 vs cash');
 assert.ok((await content('detail')).includes('Minimum order'));
 if([1366,390].includes(w)&&!released)await p.screenshot({path:'carrying/wallet'+w+'.png'});
 let grade=await p.evaluate(()=>{
  let n=0,unknown=0;
  for(let r of data.paths){
    let s=r.s;
    for(const [k,v] of Object.entries({rule:s.plan,path:s.route,fee:s.fee,exit:+s.stress,venue:s.quote}))$(k).value=String(v);
    $('fee').dispatchEvent(new Event('change'));
    if(Number($('seek').max)!==r.r.length-1)throw Error('duration');
    if(!s.known)unknown++;
    if($('total').textContent!==(s.known?'$'+(s.available/1e11).toFixed(2):'Unknown'))throw Error('amount');
    if(s.known===($('delta').textContent==='Missing sale data'))throw Error('flag');
    for(let i of [0,r.r.length-1]){
      $('seek').value=i;$('seek').dispatchEvent(new Event('input'));
      if(!$('detail').textContent||/NaN|undefined/.test($('detail').textContent))throw Error('period')
    }
    n++
  }
  return [n,unknown]
 });
 assert.deepEqual(grade,[96,2]);
 await p.locator('#reset').click();
 await check();assert.equal(await content('total'),'$7.28');
 for(const id of ['machine','quotes','method','wallet']){
  await p.locator('nav a[href="#'+id+'"]').click();
  await p.locator('#'+id).waitFor({state:'visible'});
  assert.equal(await p.locator('section:visible').count(),1);
  if(id==='machine'){
   for (const [name,x,y]of [['JUP','5.2%','56 complete'],['PYTH','10.0%','55 complete'],['RAY','4.5%','60 complete']]){
    await p.selectOption('#asset',name);
    assert.ok((await content('truth')).includes(y));
    assert.ok((await content('costs')).includes(x),await content('costs'));
    assert.ok((await content('odds')).includes('100.0%'));
    await check();
   }
   if(w===1366&&!released)await p.screenshot({path:'carrying/machine1366.png'});
  }
  if(id==='quotes'){
   assert.ok((await content('match')).startsWith('176 of 193'));
   await p.selectOption('#subset','all');
   assert.ok((await content('match')).startsWith('5,677 of 5,806'));
   assert.ok((await content('budgettext')).includes('105 reached'));
  }
  await check();
 }
 const links=await p.evaluate(()=>Array.from(document.links).filter(x=>!x.hash).map(x=>x.href));
 if(released)for(let item of links)assert.ok(item.startsWith('file:')&&fs.existsSync(fileURLToPath(item)),item);
 assert.ok(calls.every(s=>s===url||s.startsWith('data:')));
 console.log(w,grade,'passed');await ctx.close();
}
withBrowser(async b=>{for(const w of [1366,390,1000,768,560,320])await test(b,w)}).catch(e=>{console.log(String(e.stack).slice(0,670));process.exitCode=1})
