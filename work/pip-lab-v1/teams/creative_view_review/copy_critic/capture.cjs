'use strict';
const path=require('node:path');
const fs=require('node:fs');
const {createHash}=require('node:crypto');
const {pathToFileURL,fileURLToPath}=require('node:url');
const assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../../..');
const {withBrowser}=require(path.resolve(root,'../pip-next-lab/lab.cjs'));
const tag=process.argv[2] || '825e61914e62';
assert.match(tag,/^[a-f0-9]{12}$/);
const file=path.join(root,'creative_view','Panel-'+tag+'.html');
const sha256=createHash('sha256').update(fs.readFileSync(file)).digest('hex');
assert(sha256.startsWith(tag));
const url=pathToFileURL(file).href;
const audit={sha256,viewport:'390x844',errors:0,unexpectedRequests:0,states:[]};
withBrowser(async browser=>{
  const ctx=await browser.newContext({offline:true,locale:'en-US',viewport:{width:390,height:844},
        colorScheme:'dark',serviceWorkers:'block'});
  await ctx.route('**/*',r=>{
    if(r.request().url()===url)return r.continue();
    audit.unexpectedRequests++;
    return r.abort();
  });
  const page=await ctx.newPage();
  page.setDefaultTimeout(10000);
  page.on('pageerror',()=>++audit.errors);
  await page.goto(url);
  await page.waitForSelector('html[data-ready=yes]');
  const chart=page.locator('#chart');
  const choose=async (group,value)=>page.locator('button[data-'+group+'='+value+']').press('Enter');
  const selected=()=>page.evaluate(()=>['window','cost','mode'].map(key=>
     document.querySelector('button[data-'+key+'][aria-pressed=true]').dataset[key]));
  assert.deepEqual(await selected(),['later','standard','Keep']);
  audit.static=await page.locator('#ideas').innerText();
  audit.links=await page.locator('a[href]').evaluateAll(list=>list.map(a=>[a.textContent.trim(),a.getAttribute('href')]));
  for(const a of audit.links){
    if(a[1].startsWith('#')){
      assert(await page.locator(a[1]).count());
      continue;
    }
    const dest=new URL(a[1],url);
    assert.equal(dest.protocol,'file:');
    const local=fileURLToPath(dest);
    a[1]=path.relative(root,local).split(path.sep).join('/')+dest.hash;
    if(!fs.existsSync(local))a.push('missing');
    else if(dest.hash==='#bees'){
      const source=fs.readFileSync(local,'utf8');
      assert(source.includes('location.hash.slice(1)') && source.includes('switchStudy(Object.hasOwn(modes,openCase)'));
      a.push('hash route in saved file');
    }
  }
  for(const period of ['later','early']){
    await choose('window',period);
    for(const cost of ['standard','stress']){
      await choose('cost',cost);
      for(const mode of ['Keep','Replace','Reset','Hold','BTC']){
        await choose('mode',mode);
        assert.deepEqual(await selected(),[period,cost,mode]);
        const row=await page.evaluate(()=>Object.fromEntries(
          ['lead','sales','balance','change','priceHint','mainKey','otherKey','insight','reason','gain','costs',
           'net','win','drawdown','without','declines','what','method','evidence','sizes','sizing','stressReason','vote']
          .map(id=>[id,document.getElementById(id).innerText.trim()])));
        const last=await chart.getAttribute('aria-valuetext');
        await chart.press('Home');
        const first=await chart.getAttribute('aria-valuetext');
        if(period==='later' && cost==='standard' && mode==='Keep'){
          await chart.evaluate(el=>{
            for(let i=0;i<11;i++)el.dispatchEvent(new KeyboardEvent('keydown',{key:'PageUp'}));
            for(let i=0;i<5;i++)el.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight'}));
          });
          audit.index335=await chart.getAttribute('aria-valuetext');
        }
        assert.equal(await page.locator('#ideas').innerText(),audit.static);
        audit.states.push({period,cost,mode,...row,first,last});
      }
    }
  }
  assert.equal(audit.errors+audit.unexpectedRequests,0);
  assert.equal(audit.states.length,20);
  const out=path.join(__dirname,'Capture-'+tag+'.json');
  const report=JSON.stringify(audit,null,2)+'\n';
  if(fs.existsSync(out))assert.equal(fs.readFileSync(out,'utf8'),report);
  else fs.writeFileSync(out,report,{flag:'wx'});
  console.log(audit.states.length,'views',audit.links.length,'links',audit.links.filter(x=>x[2]==='missing').length,'missing');
  await ctx.close();
}).catch(e=>{console.error(e.message.slice(0,250));process.exitCode=1});
