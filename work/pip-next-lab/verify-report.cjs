const {withBrowser}=require('./lab.cjs');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const dest=process.argv.includes('installed')?path.resolve('../../outputs/Pip-Market-Replay'):path.resolve('preview');
const rows=JSON.parse(fs.readFileSync(path.join(dest,'Models.json'),'utf8')).records;
withBrowser(async browser=>{
 for(const [width,height] of [[1280,900],[390,852],[320,700]]){
  const ctx=await browser.newContext({viewport:{width,height},locale:'en-US'});
  const p=await ctx.newPage();let errors=[],remote=0;
  p.on('pageerror',e=>errors.push(e.message.slice(0,128)));
  p.on('console',e=>{if(e.type()==='error')errors.push(e.text().slice(0,120))});
  await ctx.route('**/*',r=>{if(!r.request().url().startsWith('file:')){remote++;return r.abort()}return r.continue()});
  await p.goto(pathToFileURL(path.join(dest,'Replay.html')).href);
  assert.equal(await p.locator('#lines tr').count(),7);
  assert.equal(await p.locator('#strategies tr').count(),6);
  assert.equal(await p.locator('#paths tr').count(),7);
  for(const type of ['proxy','stress','locked']){
    await p.locator('[data-mode="'+type+'"]').click();
    const words=await p.locator('#sum').innerText();
    const checks=rows.filter(t=>t.gates.base);
    if(checks.some(t=>!t[type]))assert.equal(words,'Incomplete');
    else{
      let n=checks.reduce((sum,row)=>sum+row[type].net,0);
      assert.equal(words,(n<0?'−':n>0?'+':'')+'$'+Math.abs(n).toFixed(4));
    }
    assert.equal(await p.locator('button[aria-pressed="true"]').count(),1);
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    assert(!/(undefined|NaN|null)/.test(await p.locator('body').innerText()));
    if(type==='proxy'&&width>=390){
      await p.evaluate(()=>scrollTo(0,0));
      await p.screenshot({path:'replay-'+width+'.png'});
    }
  }
  await p.locator('details summary').first().click();
  assert(await p.locator('details[open]').first().isVisible());
  assert.equal(remote,0);
  assert.deepEqual(errors,[]);
  console.log('Verified local replay '+width+'px on three cost scenarios, six filters and seven approvals.');
  await ctx.close();
 }
}).catch(e=>{console.error(e.stack.slice(0,420));process.exitCode=1})
