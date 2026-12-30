const {withBrowser}=require('../../pip-next-lab/lab.cjs');
const {pathToFileURL,fileURLToPath}=require('node:url');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const mode=process.argv[2]||'fixture6';
assert.ok(/^(?:fixture6|stage6|preview[136]|published)$/.test(mode));
const pub=mode==='published',fixture=mode==='fixture6';
const url=pathToFileURL(path.resolve(pub?'../../../outputs/Pip-Leap/Reader/Reader.html':'meter/'+mode+'/Reader.html')).href;
async function check(b,w){
 const c=await b.newContext({offline:true,serviceWorkers:'block',locale:'en-US',viewport:{width:w,height:w>700?945:815}});
 const p=await c.newPage(),errors=[],calls=[];
 p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,150))});
 p.on('pageerror',e=>errors.push(String(e).slice(0,150)));
 p.on('request',r=>calls.push(r.url()));p.setDefaultTimeout(8000);
 await p.goto(url);await p.evaluate(()=>document.fonts.ready);
 const data=JSON.parse(await p.locator('#data').textContent());
 assert.equal(await p.locator('#demo').isVisible(),fixture);
 assert.equal(await p.locator('#hours button').count(),data.rows.length);
 if(pub)for(const el of await p.locator('a').all()){
  const href=new URL(await el.getAttribute('href'),url);assert.equal(href.protocol,'file:');
  assert.ok(fs.statSync(fileURLToPath(href)).isFile());
 }
 if(process.argv[3]==='shots'&&[1366,390].includes(w))await p.screenshot({fullPage:true,path:'meter/reader-'+mode+'-'+w+'.png'});
 for(const r of data.rows){
  await p.locator('#hours button[value="'+r.h+'"]').click();
  assert.equal(await p.locator('#hours button[aria-pressed=true]').count(),1);
  for(const key of ['whole','pool']){
   const sel=p.locator('#market button[value="'+key+'"]');await sel.click();
   assert.equal(await sel.getAttribute('aria-pressed'),'true');
   const q=r[key],pool=r.pool,f=x=>x.toLocaleString('en-US');
   const expected=[pool.n,pool.fields,pool.both_risks,pool.price_pair].map((x,i)=>i&&!pool.n?'—':f(x));
   assert.deepEqual(await p.locator('.stats strong').allTextContents(),expected);
   const lines=await p.locator('#meters b').allTextContents();
   assert.deepEqual(lines,['reported','fields','rug_yes','both_risks','chart','price_pair'].map(v=>q.n?f(q[v])+' / '+f(q.n):'No reviews'));
   const z=r.extra[key],t=z.table;
   assert.deepEqual(await p.locator('#ages dd').allTextContents(),[t.fresh[6],t.late[6],q.present_but_old-t.late[6],t.absent[6],q.missing-t.absent[6]].map(v=>q.n?f(v):'—'));
   assert.deepEqual(await p.locator('#fieldCounts dd').allTextContents(),z.gaps.map(v=>q.n?f(v):'—'));
   assert.ok((await p.locator('#recurs').textContent()).includes(z.bins.filter(x=>x>0).length+' of '+r.h*4));
   if(!(await p.locator('#fieldCounts').isVisible()))await p.locator('details summary').first().click();
   const issues=await p.evaluate(()=>[...document.querySelectorAll('main,body,section,header,article,.pair,.topline,.stats>div,dl>div,button,dd,.panel,.head,.bar,#reading,.callout,.deck')].filter(e=>e.clientWidth&&e.scrollWidth>e.clientWidth+2).map(e=>[innerWidth,e.className||e.tagName,e.clientWidth,e.scrollWidth]).slice(0,5));
   assert.deepEqual(issues,[]);
   assert.ok(!/NaN|undefined|Infinity/.test(await p.locator('body').innerText()));
   assert.deepEqual(errors,[]);assert.deepEqual(calls,[url]);
  }
 }
 console.log(w,data.rows.length*2,'views passed');await c.close();
}
withBrowser(async b=>{for(const w of [1366,390,1000,768,560,352,320])await check(b,w)}).catch(e=>{console.log(String(e.stack).slice(0,770));process.exitCode=1});