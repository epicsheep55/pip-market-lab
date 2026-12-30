const {withBrowser}=require('../../pip-next-lab/lab.cjs');
const {pathToFileURL,fileURLToPath}=require('node:url');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const released=process.argv[2]==='published';
const url=pathToFileURL(path.resolve(released?'../../../outputs/Pip-Leap/Time/Time.html':'sol_span/preview/Time.html')).href;
async function test(b,w){
 const ctx=await b.newContext({viewport:{width:w,height:w>700?965:836},offline:true,serviceWorkers:'block',locale:'en-US',timezoneId:'Asia/Jerusalem'});
 const p=await ctx.newPage(),errors=[],calls=[];
 p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,120))});
 p.on('pageerror',e=>errors.push(String(e).slice(0,180)));
 p.on('request',r=>calls.push(r.url()));
 p.setDefaultTimeout(8500);
 await p.goto(url);await p.evaluate(()=>document.fonts.ready);
 const check=async()=>{
  const errors2=await p.evaluate(()=>[...document.querySelectorAll('body,main,main section,article,button,nav a,dd,.stats>div,.matrix>div,.bar,.flow,.note,.meter,.filters,.line,.timeline,#scale,#detail')].filter(x=>x.clientWidth&&x.scrollWidth>x.clientWidth+2).map(x=>[x.className||x.id||x.tagName,x.clientWidth,x.scrollWidth]).slice(0,5));
  assert.deepEqual(errors2,[]);assert.deepEqual(errors,[]);
  assert.ok(!/NaN|undefined|Infinity/.test(await p.locator('body').innerText()));
  assert.equal(await p.locator('section:visible').count(),1);
 };
 const content=async id=>await p.locator('#'+id).innerText();
 const shot=async tag=>{if([1366,390].includes(w)&&!released)await p.screenshot({path:'sol_span/'+tag+w+'.png'})};
 await check();await shot('time');
 assert.equal(await content('num'),'19 / 815');
 assert.equal(await content('short'),'−0.89¢');assert.equal(await content('long'),'−0.61¢');
 assert.equal(await content('lwin'),'5 of 19 beat cash');
 await p.selectOption('#case','2');
 assert.equal(await content('long'),'+0.15¢');assert.equal(await content('trim'),'−0.11¢');
 let n=await p.evaluate(()=>{
  let count=0;
  for(const q of ['plain','bounds'])for(const group of ['all','rising','falling','mixed','unknown']){
    for(let j=0;j<5;j++){
     $('pool').value=q;$('subset').value=group;$('case').value=String(j);
     $('case').dispatchEvent(new Event('change'));
     const m=stats.groups[j][q][group],a=m.n;
     if(chartRows.length!==a||($('day').disabled!==(a<2)))throw Error('range');
     if($('short').textContent!==cents(value(m.short.mean))||$('long').textContent!==cents(value(m.long.mean)))throw Error('mean');
     for(let v of [0,a-1])if(v>=0&&a){
      $('day').value=v;$('day').dispatchEvent(new Event('input'));
      if(!$('detail').textContent.includes(usd(chartRows[v].x)))throw Error('date');
     }
     count++;
    }
  }
  return count
 });
 assert.equal(n,50);await check();
 await p.locator('#reset').click();
 await p.selectOption('#pool','plain');assert.equal(await content('long'),'−1.68¢');
 assert.equal(await content('num'),'815 / 815');await check();
 for(const id of ['periods','machine','terms','study']){
   await p.locator('nav a[href="#'+id+'"]').click();
   await p.locator('#'+id).waitFor({state:'visible'});await check();
   if(id==='machine'){
    assert.ok((await content('mc')).includes('39.71%'));await shot('mc');
   }
   if(id==='periods'){assert.equal(await p.locator('#lines .line').count(),4);await shot('quarters')}
 }
 const links=await p.evaluate(()=>Array.from(document.links).filter(x=>!x.hash).map(x=>x.href));
 if(released)for(let item of links)assert.ok(item.startsWith('file:')&&fs.existsSync(fileURLToPath(item)),item);
 assert.ok(calls.every(s=>s===url||s.startsWith('data:')));
 console.log(w,'50 selections + 4 panels passed');await ctx.close();
}
withBrowser(async b=>{for(const w of [1366,390,1000,768,560,320])await test(b,w)}).catch(e=>{console.log(String(e.stack).slice(0,670));process.exitCode=1})
