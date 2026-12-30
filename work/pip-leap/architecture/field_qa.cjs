const {withBrowser}=require('../../pip-next-lab/lab.cjs');
const {pathToFileURL,fileURLToPath}=require('node:url');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const mode=process.argv[2]||'mixed',shots=process.argv.includes('shots'),fast=process.argv.includes('fast');
assert.ok(/^(?:complete|blank|mixed|stage|interim|published)$/.test(mode));
const pub=mode==='published',preview=!pub&&mode!=='stage';
const url=pathToFileURL(path.resolve(pub?'../../../outputs/Pip-Leap/Field/Field.html':'field/'+mode+'/Field.html')).href;
async function test(b,w){
 const c=await b.newContext({viewport:{width:w,height:w>700?965:843},offline:true,locale:'en-US',serviceWorkers:'block',timezoneId:'Asia/Jerusalem'});
 const p=await c.newPage(),calls=[],failures=[];
 p.on('console',m=>{if(m.type()==='error')failures.push(m.text().slice(0,130))});
 p.on('pageerror',e=>failures.push(e.stack.slice(0,204)));p.on('request',r=>calls.push(r.url()));
 p.setDefaultTimeout(6500);await p.goto(url);await p.evaluate(()=>document.fonts.ready);
 const d=JSON.parse(await p.locator('#observations').textContent());
 assert.equal(await p.locator('#example').isVisible(),preview);
 let seen=0;
 const check=async()=>{
    assert.deepEqual(failures,[]);
    const f=await p.evaluate(()=>{
       const widthIssues=[...document.querySelectorAll('body,header,main,h1,.stats>div,.board,#numbers strong,.panel,.mark,dl>div,.choice,#plotNote,footer,.bar,#controls,label,.callout,summary,p,a#packet,#tabs a')].filter(e=>e.clientWidth&&e.scrollWidth>e.clientWidth+2).map(e=>[innerWidth,e.className||e.id||e.tagName,e.clientWidth,e.scrollWidth,e.innerText?.slice(0,35)]).slice(0,4);
       const bad=/undefined|Infinity|NaN|\[object Object\]|(?:^|\s)null(?:$|\s)/.test(document.body.innerText);
       const ids=[...document.querySelectorAll('[id]')].map(x=>x.id);
       return {widthIssues,bad,unique:ids.length===new Set(ids).size,missing:[...document.querySelectorAll('.mark[aria-pressed=true]')].length!==1};
    });
    assert.deepEqual(f,{widthIssues:[],bad:false,unique:true,missing:false});
    assert.deepEqual(calls,[url]);
    if(pub)for(const href of await p.locator('a').evaluateAll(nodes=>nodes.map(a=>a.href))){
       const target=new URL(href);
       assert.equal(target.protocol,'file:');
       assert.ok(fs.statSync(fileURLToPath(target)).isFile());
    }
    seen++;
 };
 const cycle=async()=>{
   const clicked=await p.evaluate(()=>{
     const mark=document.querySelectorAll('.mark');
     for(let i=0;i<mark.length;i++){
       mark[i].click();
       if(mark[i].getAttribute('aria-pressed')!=='true'||!document.querySelector('#reading').textContent)throw Error('selection');
       const data=[...document.querySelectorAll('#details dd,#details p')].map(el=>el.textContent).join(' ');
       if(/undefined|NaN|Infinity/.test(data))throw Error('details');
     }
     return mark.length;
   });
   assert.ok(clicked>0);await check();
 };
 for(const tab of ['quotes','wait','timing','four']){
    const t=p.locator('[data-tab='+tab+']');
    await t.click();await p.waitForFunction(k=>document.querySelector('[data-tab="'+k+'"]').getAttribute('aria-current')==='true',tab);
    assert.equal(await p.locator('#numbers strong').count(),4);
    await check();
    if(shots&&[1366,390].includes(w))await p.screenshot({fullPage:true,path:'field/'+mode+'-'+tab+'-'+w+'.png'});
    await cycle();
    const all=await p.locator('#controls select').evaluateAll(nodes=>nodes.map(el=>[el.id,[...el.options].map(o=>o.value)]));
    for(const [id,vals]of all){
     for(const v of vals){
      if(fast&&v!==vals.at(-1))continue;
      await p.locator('#'+id).selectOption(v);
      assert.equal(await p.locator('#'+id).inputValue(),v);
      await check();
     }
    }
    if(tab==='quotes'){
      assert.equal(await p.locator('.mark').count(),d.quotes.through);
      for(const c of d.quotes.scenarios){
       assert.equal(c.recovery,c.fee===50000?595129:592371);
       assert.equal(c.gain,c.needed);
       if(!c.storage)assert.equal(c.gain,c.fee===50000?626130:620613);
       if(c.storage>1000000)assert.equal(c.stop_min,null);
       else assert.ok(c.stop_min>0&&c.stop_min<=601400);
      }
      assert.ok((await p.locator('#details').innerText()).includes('95% check allows a loss'));
      await p.locator('#display').selectOption('min');
      const feeTable=p.locator('#feeSavings');
      assert.equal(await feeTable.count(),1);
      if(d.charges.later.n){
       const x=d.charges.later;
       assert.equal(await feeTable.locator('.chargeColumns dd').count(),8);
       assert.equal(await feeTable.locator('.chargeColumns dd').nth(2).textContent(),String(x.groups.switch));
       assert.equal(x.low.positive-x.normal.positive,x.groups.switch);
       await feeTable.locator('summary').click();
       await check();
       if(shots&&[1366,390].includes(w))await feeTable.screenshot({path:'field/'+mode+'-fees-'+w+'.png'});
       await feeTable.locator('summary').click();
      }else{
       assert.equal(await feeTable.locator('dd').count(),0);
       assert.ok((await feeTable.innerText()).includes('No later minimum'));
      }
      const cash=d.quotes.scenarios.at(-1).later;
      const text=await p.locator('#numbers strong').nth(1).textContent();
      if(cash.n===0)assert.equal(text,'—');
      if(cash.mean!==null&&Math.abs(cash.mean)>=.01)assert.ok(text.includes(Math.abs(cash.mean).toLocaleString('en-US',{maximumFractionDigits:2,minimumFractionDigits:2})));
    }
    if(tab==='wait'){
      const n=d.wait.blocks.length;
      const expected=n>3?['0','1','2']:['0'];
      assert.deepEqual(await p.locator('#scope option').evaluateAll(nodes=>nodes.map(a=>a.value)),expected);
      for(const scope of expected){
        await p.locator('#scope').selectOption(scope);
        assert.equal(await p.locator('.mark').count(),scope==='0'?n:scope==='1'?3:n-3);
        await check();
      }
    }
    if(tab==='timing')assert.equal(await p.locator('.mark').count(),d.timing.n);
    if(tab==='four')assert.equal(await p.locator('.mark').count(),d.four.through);
    await p.locator('details.foot > summary').click();await check();
 }
 const old=await p.locator('#clock').textContent();await p.locator('#tz').selectOption('0');
 assert.notEqual(await p.locator('#clock').textContent(),old);await check();
 console.log(w,'passed',seen,'views. local request count',calls.length);await c.close();
}
withBrowser(async b=>{for(const w of (fast?[1366,390,320]:[1366,390,1000,768,560,352,320]))await test(b,w)}).catch(err=>{console.log(String(err.stack).slice(0,1040));process.exitCode=1});
