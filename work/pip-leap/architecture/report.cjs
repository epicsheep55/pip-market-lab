const {withBrowser}=require('../../pip-next-lab/lab.cjs');
const {pathToFileURL,fileURLToPath}=require('node:url');
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict');
const dest=path.resolve(process.argv[2]==='published'?'../../../outputs/Pip-Leap':'preview','Research.html');
const local=pathToFileURL(dest).href;
async function check(b,w){
 const ctx=await b.newContext({viewport:{width:w,height:w<750?870:950},locale:'en-US',timezoneId:'Asia/Jerusalem',serviceWorkers:'block',offline:true});
 const p=await ctx.newPage();const errors=[],urls=[];
 p.on('pageerror',e=>errors.push(e.message.slice(0,180)));
 p.on('console',msg=>{if(msg.type()==='error')errors.push(msg.text().slice(0,180))});
 p.on('request',r=>urls.push(r.url()));
 p.setDefaultTimeout(9000);
 await p.goto(local,{waitUntil:'load'});await p.evaluate(()=>document.fonts.ready);
 assert.deepEqual(errors,[]);
 const visible=async()=>{
   const info=await p.evaluate(()=>[document.body.clientWidth,document.body.scrollWidth,
      /undefined|NaN|null|\[object Object\]/.test(document.body.innerText),
      Array.from(document.querySelectorAll('.gridline .value,.timebar output,.headline,.hurdle,h1,h2,h3')).filter(x=>x.clientWidth&&x.scrollWidth>x.clientWidth+2).map(x=>x.innerText).slice(0,4)]);
   assert.ok(info[1]<=info[0],JSON.stringify(info));assert.equal(info[2],false);assert.deepEqual(info[3],[]);
 };
 const shot=async name=>{if([1366,390].includes(w))await p.screenshot({path:'study-'+name+'-'+w+'.png',animations:'disabled'})};
 const str=id=>p.locator('#'+id).innerText();
 assert.equal(await str('leftNum'),'$9.70');assert.equal(await str('rightNum'),'$6.82');
 assert.equal(await str('sharedLeft'),'+$0.81');assert.equal(await str('sharedRight'),'−$1.38');
 assert.equal(await p.locator('#chart svg path').count(),2);
 await visible();await shot('top');
 await p.locator('#date').focus();await p.keyboard.press('Home');assert.equal(await str('pointB'),'Solana-linked before start');
 await p.keyboard.press('End');assert.equal(await str('pointA'),'Mixed ended');
 for(const r of ['C04','LAGGARD','RELATIVE','C02']){
    await p.locator('button[data-rule="'+r+'"]').click();
    for(const key of ['no_cost','ten_bp','fifty_bp','with_stop','without_lag','sol_stress','primary']){
     await p.locator('#scenario').selectOption(key);await visible();
     assert.equal(await p.locator('#returns .gridline:not(.labels)').count(),2)
    }
 }
 await p.locator('#returns').scrollIntoViewIfNeeded();
 assert.equal(await p.locator('#pastGrid .gridline:not(.labels)').count(),4);
 assert.equal(await p.locator('#slower .gridline:not(.labels)').count(),7);
 await p.locator('nav a[href="#costs"]').click();await p.waitForSelector('#costs:visible');await p.evaluate(()=>window.scrollTo(0,0));
 assert.equal(await str('hurdle'),'+17.49%');assert.equal(await str('available'),'−$0.12254');
 await visible();await shot('costs');
 for(const [key,v]of [['both_reused','+4.18%'],['bridge_reused','+10.89%'],['both_new','+17.49%']]){
   await p.locator('button[data-key="'+key+'"]').click();assert.equal(await str('hurdle'),v);
   for(const k of [70,500,2000,0]){
    await p.locator('button[data-gain="'+k+'"]').click();await visible();
   }
 }
 await p.locator('#gain').focus();await p.keyboard.press('Home');
 assert.match(await str('stopNote'),/crosses/);
 await p.locator('nav a[href="#teams"]').click();
 await p.waitForSelector('#teamGrid article');assert.equal(await p.locator('#teamGrid article').count(),8);assert.equal(await p.locator('.crew span').count(),119);
 await p.locator('#teamGrid summary').first().click();await visible();
 await p.locator('nav a[href="#files"]').click();await p.waitForSelector('#evidence article');
 const links=await p.locator('a').evaluateAll(list=>list.filter(a=>!a.getAttribute('href').startsWith('#')&&a.protocol==='file:').map(a=>a.href));
 for(const link of links){const f=fileURLToPath(link);assert.equal(path.dirname(f),path.dirname(dest));assert.ok(fs.statSync(f).size>0)}
 await visible();assert.deepEqual(errors,[]);assert.ok(urls.every(u=>u.startsWith('data:')||u===local),urls.join(',').slice(0,100));
 console.log(w,'OK',links.length,'local links',urls.length,'requests');
 await ctx.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await check(b,w)}).catch(e=>{console.log(String(e.stack).slice(0,1150));process.exitCode=1})
