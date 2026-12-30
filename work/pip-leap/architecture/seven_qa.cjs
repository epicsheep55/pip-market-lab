const {withBrowser}=require('../../pip-next-lab/lab.cjs');
const {pathToFileURL,fileURLToPath}=require('node:url');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const mode=process.argv[2]||'stage',pub=mode==='published';
assert.ok(['stage','published'].includes(mode));
const url=pathToFileURL(path.resolve(pub?'../../../outputs/Pip-Leap/Replay/Seven.html':'seven/stage/Seven.html')).href;
async function test(b,w){
 const c=await b.newContext({viewport:{width:w,height:w>700?962:845},offline:true,serviceWorkers:'block',locale:'en-US',timezoneId:'Asia/Jerusalem'});
 const p=await c.newPage(),calls=[],errors=[];
 p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,150))});
 p.on('pageerror',err=>errors.push(err.stack.slice(0,180)));p.on('request',r=>calls.push(r.url()));
 p.setDefaultTimeout(4900);
 try{
  await p.goto(url);await p.evaluate(()=>document.fonts.ready);
  assert.deepEqual(errors,[]);
  assert.equal(await p.locator('#choices button').count(),7);
  assert.equal(await p.locator('#day option').count(),64);
  assert.equal(await p.locator('#tests .pos').count(),1);
  assert.equal(await p.locator('#tests .neg').count(),5);
  assert.ok((await p.locator('#stats').innerText()).includes('96 / 218'));
  if([1366,390,320].includes(w))await p.screenshot({path:'seven/'+mode+'-'+w+'.png',fullPage:true});
  if(pub)for(const link of await p.locator('a').evaluateAll(a=>a.map(x=>x.href))){
    const file=new URL(link);assert.equal(file.protocol,'file:');assert.ok(fs.statSync(fileURLToPath(file)).isFile());
  }
  await p.locator('#next').click();await p.selectOption('#model','clock');
  assert.equal(await p.locator('#day').inputValue(),'1');
  await p.locator('#back').click();assert.ok(await p.locator('#back').isDisabled());
  await p.locator('#choices button[data-name=ZEC]').click();await p.selectOption('#offset','1');
  assert.equal(await p.locator('#day option').count(),6);
  await p.locator('#reset').click();assert.equal(await p.locator('#model').inputValue(),'20');
  for(const e of await p.locator('details summary').all())await e.click();
  const result=await p.evaluate(sweep=>{
    const get=id=>document.getElementById(id),data=JSON.parse(get('data').textContent),problems=[];
    let count=0,views=0;
    const change=(id,v)=>{get(id).value=v;get(id).dispatchEvent(new Event('change'))}
    const ok=(x,k)=>{if(!x)throw new Error(k+' failed')}
    function layout(){
      for(const el of document.querySelectorAll('header,footer,body,main,h1,nav,.tag,.notice,label,.checks>div,.actions,p,button,.fields>div,.card,.stats>div,summary,.legend')){
        if(el.clientWidth&&el.scrollWidth>el.clientWidth+2)problems.push([innerWidth,el.id||el.className||el.tagName,el.clientWidth,el.scrollWidth,el.innerText.slice(0,24)]);
      }
      ok(!/NaN|undefined|Infinity|\[object Object\]/.test(document.body.innerText),'contents');
      ok(document.querySelectorAll('#choices button[aria-pressed=true]').length===1,'coin');
      views++;
    }
    const ids=[...document.querySelectorAll('[id]')].map(e=>e.id);ok(ids.length===new Set(ids).size,'ids');
    for(const set of [0,1]){
     change('offset',set);
     for(const k of ['0','20','50','clock']){
      change('model',k);layout();
      const block=data.cases[k][set];let n=0,pnl=0,ctl=0,gains=0;
      for(const sym of data.coins){
        const cases=data.rows.filter(r=>r.set===set&&r.pick===sym),agg=block.coins[sym];
        document.querySelector('button[data-name="'+sym+'"]').click();
        ok(agg.picked===cases.length&&get('day').options.length===cases.length,'picks');
        n+=cases.length;
        cases.forEach((r,i)=>{
          const exit=k==='clock'?r.end:r.sell;
          const calc=(+exit/+r.start)*(100-(k==='clock'?.20:Number(k)/100))-100;
          ok(Math.abs(calc-r.returns[k])<1e-9,'return');
          pnl+=calc;ctl+=r.control[k];gains+=+(calc>1e-10);
          if(sweep||i===0||i===cases.length-1){
            change('day',i);
            const f=[...get('receipt').querySelectorAll('b')].map(e=>e.textContent);
            ok(f.length===4&&f[1]===r.start+' USDT'&&f[2]===exit+' USDT','entry/exit');
            ok(get('day').selectedOptions[0].textContent===new Date(r.t*1e3).toISOString().slice(0,10),'time');
            ok(get('back').disabled===(i===0)&&get('next').disabled===(i===cases.length-1),'ends');count++;
          }
        })
        if(sweep||sym==='TAO')layout();
      }
      ok(Math.abs(pnl/n-block.all.mean)<1e-9&&Math.abs(ctl/n-block.all.strongest)<1e-9&&gains===block.all.positive,'mean');
     }
    }
    return {count,views,problems:problems.slice(0,5)};
  },[1366,320].includes(w));
  assert.deepEqual(result.problems,[]);assert.deepEqual(errors,[]);assert.deepEqual(calls,[url]);
  console.log(w,result.count,'dates across models',result.views,'views');
 } finally {await c.close()}
}
withBrowser(async b=>{for(const w of [1366,390,1000,768,560,352,320])await test(b,w)}).catch(e=>{console.log(e.stack.slice(0,1000));process.exitCode=1});
