const {withBrowser}=require('../../pip-next-lab/lab.cjs');
const {pathToFileURL,fileURLToPath}=require('node:url');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'), crypto=require('node:crypto');
const mode=process.argv[2],shots=process.argv.includes('shots');
assert.ok(/^(?:fixture-[a-z]+-[a-z0-9]+|stage|published)$/.test(mode));
const pub=mode==='published', fixture=mode.startsWith('fixture-');
const url=pathToFileURL(path.resolve(pub?'../../../outputs/Pip-Leap/Overnight/Overnight.html':'overnight_pairs/'+mode+'/Overnight.html')).href;
const pathzip=fileURLToPath(new URL('Pairs.zip',url));
const hash=crypto.createHash('sha256').update(fs.readFileSync(pathzip)).digest('hex');
async function check(b,w){
 const c=await b.newContext({offline:true,serviceWorkers:'block',locale:'en-US',viewport:{width:w,height:w>700?955:815}});
 const p=await c.newPage(),errors=[],calls=[];
 p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,190))});
 p.on('pageerror',m=>errors.push(String(m).slice(0,160)));
 p.on('request',r=>calls.push(r.url()));p.setDefaultTimeout(8400);
 await p.goto(url);await p.evaluate(()=>document.fonts.ready);
 assert.deepEqual(errors,[]);
 assert.equal(await p.locator('#demo').isVisible(),fixture);
 assert.equal(await p.locator('article').count(),12);
 assert.ok((await p.locator('.mono').textContent()).endsWith(hash));
 assert.equal(await p.locator('article:not([hidden])').getAttribute('id'),'p16f20');
 if(pub)for(const el of await p.locator('a').all()){
  const href=new URL(await el.getAttribute('href'),url);assert.equal(href.protocol,'file:');
  assert.ok(fs.statSync(fileURLToPath(href)).isFile());
 }
 if(shots&&[1366,390].includes(w))await p.screenshot({fullPage:true,path:'overnight_pairs/check-'+mode+'-'+w+'.png'});
 const baseline=await p.locator('#lead').textContent();
 const err=await p.evaluate(()=>{
    const problems=[];
    const node=s=>document.querySelector(s);
    const all=s=>[...document.querySelectorAll(s)];
    for(const h of [16,12,8,4])for(const b of [0,20,50]){
       node('#period button[value="'+h+'"]').click();
       node('#fees button[value="'+b+'"]').click();
       const show=all('article:not([hidden])'),id='p'+h+'f'+b;
       if(show.length!==1||show[0].id!==id||show[0].offsetHeight<100)problems.push([id,'panel']);
       const val=all('button[aria-pressed=true]').map(v=>Number(v.value));
       if(val.length!==2||val[0]!==h||val[1]!==b)problems.push([id,'controls']);
       if(!node('#announce').textContent.includes(h+' h'))problems.push([id,'announcement']);
       all('details').filter(t=>t.clientWidth).forEach(el=>el.open=true);
       const cuts=all('body,main,article,section,.pane,.card,.controls,.controlset,.pills,button,summary,.metric,.rule,.base,.tagline,.base>div,.statline,.eyebrow,.card>*,h2,.lock,details,header,footer,.mono').filter(el=>el.clientWidth && el.scrollWidth>el.clientWidth+2);
       if(cuts.length)problems.push([id,cuts.map(el=>[el.className||el.tagName,el.scrollWidth-el.clientWidth]).slice(0,2)]);
       if(/NaN|undefined|Infinity|@HASH@|@INTRO@|\bnull\b/.test(document.body.innerText))problems.push([id,'missing label']);
    }
    return problems.slice(0,3);
 });
 assert.deepEqual(err,[]);
 assert.equal(await p.locator('#lead').textContent(),baseline);
 const btn=p.locator('#period button[aria-pressed=true]');
 await btn.press('ArrowRight');assert.equal(await btn.getAttribute('value'),'16');
 await p.locator('#fees button[aria-pressed=true]').press('Home');
 assert.equal(await p.locator('article:not([hidden])').getAttribute('id'),'p16f0');
 assert.deepEqual(errors,[]);assert.deepEqual(calls,[url]);
 console.log(w,12,'views passed');await c.close();
}
withBrowser(async b=>{for(const w of (process.argv.includes('short')?[390,320]:[1366,390,1000,768,560,352,320]))await check(b,w)}).catch(e=>{console.log(String(e.stack||e).slice(0,1150));process.exitCode=1;});
