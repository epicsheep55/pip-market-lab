const {withBrowser}=require('../../pip-next-lab/lab.cjs');
const {pathToFileURL,fileURLToPath}=require('node:url');
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict');
const mode=process.argv[2]||'1', final=mode==='published';
if(!(/^(1|2|3|12|23|54|60|sample|published)$/.test(mode)))throw new Error('bad mode');
const dest=path.resolve(final?'../../../outputs/Pip-Leap/Comparison':'comparison/preview'+mode,'Vote.html');
const local=pathToFileURL(dest).href;
async function check(b,w){
 const ctx=await b.newContext({viewport:{width:w,height:w<750?890:990},locale:'en-US',timezoneId:'Asia/Jerusalem',serviceWorkers:'block',offline:true});
 const p=await ctx.newPage(),errors=[],urls=[];
 p.on('pageerror',e=>errors.push(e.message.slice(0,180)));
 p.on('console',msg=>{if(msg.type()==='error')errors.push(msg.text().slice(0,180))});
 p.on('request',r=>urls.push(r.url()));
 p.setDefaultTimeout(10000);await p.goto(local,{waitUntil:'load'});await p.evaluate(()=>document.fonts.ready);
 assert.deepEqual(errors,[]);
 const visible=async()=>{
   const info=await p.evaluate(()=>[document.body.clientWidth,document.body.scrollWidth,
    /undefined|NaN|\bnull\b|Infinity|\[object Object\]/.test(document.body.innerText),
    Array.from(document.querySelectorAll('.metric b,.td,.card b,.file,h1,h2,.timebar b,.cell')).filter(x=>x.clientWidth&&x.scrollWidth>x.clientWidth+2).map(x=>x.textContent.slice(0,50)).slice(0,8)]);
   assert.ok(info[1]<=info[0]+1&&!info[2]&&!info[3].length,JSON.stringify({w,info}));
 };
 await visible();
 const count=await p.locator('#tiles button').count();
 assert.equal(count,final||mode==='sample'?60:Number(mode));assert.equal(await p.locator('#kind option').count(),12);
 const links=await p.locator('#files a').evaluateAll(list=>list.map(a=>a.href));
 assert.ok(links.length>=11||mode==='sample');
 for(const link of links){const f=fileURLToPath(link);assert.equal(path.dirname(f),path.dirname(dest));assert.ok(fs.statSync(f).size>=0)}
 const screenshot=async part=>{if([1366,390].includes(w))await p.screenshot({path:path.resolve('comparison',mode+'-'+w+'-'+part+'.png')})};
 await screenshot('top');
 const observed=await p.evaluate(()=>JSON.parse(document.querySelector('#payload').textContent).observed);
 if(observed.length){
  const first=await p.locator('#ticker').inputValue();
  assert.equal(await p.locator('#votes span').count(),12);
  await p.locator('#coin').evaluate(x=>x.scrollIntoView());await visible();await screenshot('coin');
  for(const pair of [...new Set([first,observed.at(-1)[0],observed[Math.floor(observed.length/2)][0]])]){
   await p.selectOption('#ticker',pair);
   const items=observed.filter(r=>r[0]===pair);
   const last=items.at(-1);await p.selectOption('#coinTime',String(items.length-1));
   assert.equal(await p.locator('#votes .good').count(),last[2]);
   await p.click('#jump');assert.equal(await p.locator('#tiles button').nth(last[1]).getAttribute('aria-pressed'),'true');
   await visible()
  }
 }

 const list=await p.locator('#kind option').evaluateAll(list=>list.map(x=>x.value));
 for(const value of list){
  await p.selectOption('#kind',value);assert.equal(await p.locator('#tiles button').count(),count);
  await visible();assert.equal(await p.locator('#tiles button[aria-pressed=true]').count(),1);
  assert.equal(await p.locator('#fullCoverage .tr').count(),10);
 }
 await p.selectOption('#kind','cash');
 await p.locator('#tiles button').last().click();
 assert.ok(await p.locator('#next').isDisabled());
 if(count>1){
  await p.click('#previous');assert.equal(await p.locator('#tiles button').nth(count-2).getAttribute('aria-pressed'),'true');
  await p.click('#next');assert.equal(await p.locator('#tiles button').last().getAttribute('aria-pressed'),'true')
 }
 await p.locator('#tiles button').first().click();
 await p.locator('#clock summary').click();await p.locator('#clock').evaluate(x=>x.scrollIntoView());await visible();await screenshot('starts');
 await p.locator('#cost summary').click();await p.locator('#cost').evaluate(x=>x.scrollIntoView());await visible();
 assert.equal(await p.locator('#all .tr').count(),13);
 await screenshot('costs');
 const allOK=await p.evaluate(()=>{
   const d=JSON.parse(document.querySelector('#payload').textContent);
   for(const s of d.results.compared){
    const a=document.querySelector('#kind');a.value=s.comparison;a.dispatchEvent(new Event('change'));
    const summary=document.querySelector('#big').textContent;
    if((s.net===null)!==(summary==='Unavailable'))return false;
    const priced=Array.from(document.querySelectorAll('.cell.good,.cell.bad,.cell.flat')).length;if(priced!==s.starts)return false
   }return true
 });
 assert.ok(allOK);
 await visible();assert.deepEqual(errors,[]);assert.ok(urls.every(u=>u.startsWith('data:')||u===local));
 console.log(w,'ok',count,'starts',links.length,'links',urls.length,'requests');
 await ctx.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await check(b,w)}).catch(e=>{console.log(String(e.stack).slice(0,900));process.exitCode=1})
