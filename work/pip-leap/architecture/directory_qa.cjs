const {withBrowser}=require('../../pip-next-lab/lab.cjs');
const {pathToFileURL,fileURLToPath}=require('node:url');
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict');
const end=Number(process.argv[3]);assert.ok(Number.isInteger(end)&&end>=25&&end%2===1);
const dest=path.resolve(process.argv[2]==='published'?'../../../outputs/Pip-Leap/Directory-'+end:'directory-preview','Teams.html');
const url=pathToFileURL(dest).href;
async function check(b,w){
 const ctx=await b.newContext({viewport:{width:w,height:w<700?870:970},locale:'en-US',offline:true,serviceWorkers:'block'});
 const p=await ctx.newPage(),err=[],urls=[];
 p.on('pageerror',e=>err.push(e.message.slice(0,135)));p.on('console',e=>{if(e.type()==='error')err.push(e.text().slice(0,140))});
 p.on('request',r=>urls.push(r.url()));p.setDefaultTimeout(9500);
 await p.goto(url,{waitUntil:'load'});await p.evaluate(()=>document.fonts.ready);
 assert.deepEqual(err,[]);
 const fit=()=>p.evaluate(()=>{
   const all=[...document.querySelectorAll('.who,.desk,article span,#entries div,h1,h2')].filter(x=>x.clientWidth&&x.scrollWidth>x.clientWidth+2);
   return document.body.scrollWidth<=document.body.clientWidth+1&&!all.length&&!/undefined|NaN|\[object Object\]/.test(document.body.innerText)
 });
 assert.ok(await fit());assert.equal(await p.locator('.desk').count(),8);
 if([390,1366].includes(w))await p.screenshot({path:path.resolve('directory-top-'+w+'.png')});
 const result=await p.evaluate((end)=>{
  let count=0,staff=0;const $=id=>document.getElementById(id);
  const data=JSON.parse($('source').textContent)
  const counts=new Map()
  for(const v of data.tasks){
    const key=v.team+'/'+v.alias
    counts.set(key,(counts.get(key)||0)+1)
  }
  if(end>=57 && $('source').textContent.indexOf('partial')<0)throw Error('missing partial')
  const reported=data.receipts.reduce((sum,r)=>sum+r.count,0)
  if(reported!==data.tasks.length)throw Error('participation')
  for(const card of document.querySelectorAll('.desk')){
    card.click()
    const absent=(data.gaps||[]).filter(x=>x.team===card.dataset.key)
    if($('clockList').querySelectorAll('.hand').length!==9+(end-25)/2-absent.length)throw Error('timestamps')
    if(Boolean($('clockList').querySelector('.absent'))!==Boolean(absent.length))throw Error('missing reports')
    for(const x of absent){
       if(!$('clockList').textContent.includes(x.first+'–'+x.last))throw Error('missing time note')
       if(data.receipts.some(e=>e.team===x.team&&(e.round===x.first||e.round===x.last)))throw Error('ghost receipt')
       if(data.tasks.some(e=>e.team===x.team&&(e.round===x.first||e.round===x.last)))throw Error('ghost task')
    }
    let n=$('roster').children.length-1;
    if(n!==(card.dataset.key==='research'?14:15))throw Error('bad team');
    staff+=n;const names=Array.from($('roster').children);
    for(let i=1;i<=n;i++){
      names[i].click();
      let t=0;
      for(let j=0;j<=Math.ceil(end/12);j++){
        t+=$('entries').children.length;
        if($('next').disabled)break;
        $('next').click()
      }
      if(t!==counts.get(card.dataset.key+'/'+names[i].dataset.name))throw Error('row count '+t);
      count+=t;
      if(document.body.scrollWidth>document.body.clientWidth+1)throw Error('layout');
    }
    names[0].click();$('next').click();
    if(!$('cursor').textContent.startsWith('Page 2'))throw Error('page next');
    $('prev').click();$('round').value='16';$('round').dispatchEvent(new Event('change'));
    if(parseInt($('matches').innerText)!==n)throw Error('wrong round');
    $('reset').click()
  }
  if(count!==reported)throw Error('total')
  if(end>=57){
   for(const [r,c]of [[56,106],[57,105]]){
    if(data.tasks.filter(x=>x.round===r).length!==c)throw Error('partial')
   }
  }
  return {count,staff}
 },end);
 assert.equal(result.staff,119)
 assert.ok(result.count<=119*(end-9)-(end>=57?27:0))
 await p.locator('button[data-key="engineering"]').click();await p.fill('#filter','nonexistent term s49qx');
 assert.equal(await p.locator('#entries article').count(),0);
 await p.click('#reset');assert.equal(await p.locator('#entries article').count(),12);
 await p.selectOption('#round',String(end));await p.locator('#handoffs summary').click();assert.ok(await fit());
 if([1366,390].includes(w))await p.screenshot({path:path.resolve('directory-tasks-'+w+'.png')});
 const links=await p.locator('.downloads a').evaluateAll(l=>l.map(a=>a.href));
 for(const link of links){const f=fileURLToPath(link);assert.equal(path.dirname(f),path.dirname(dest));assert.ok(fs.statSync(f).size>0)}
 assert.deepEqual(err,[]);assert.ok(urls.every(s=>s===url||s.startsWith('data:')));
 console.log(w,'OK',result.count,links.length,'files',urls.length,'requests');
 await ctx.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await check(b,w)}).catch(e=>{console.log(String(e.stack).slice(0,670));process.exitCode=1})
