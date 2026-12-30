'use strict';
// Only this local historical page. No shared user browser state or live services.
const fs = require('node:fs'), path=require('node:path'), crypto=require('node:crypto');
const {pathToFileURL,fileURLToPath}=require('node:url');
const assert=require('node:assert/strict');
const {withBrowser}=require('../../../pip-next-lab/lab.cjs');
const [filename,run,how]=process.argv.slice(2);
assert(/^View-[0-9a-f]{12}\.html$|^Overlap\.html$/.test(filename));
assert(/^[A-Za-z0-9]+$/.test(run));
assert(['brief','all'].includes(how));
const digest=p=>crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const file=path.resolve(__dirname,filename), url=pathToFileURL(file).href;
const dir=path.join(__dirname,run);
fs.mkdirSync(dir);
const facts=JSON.parse(fs.readFileSync(path.join(__dirname,'critic/Holdings.json'),'utf8'));
const money=n=>new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'}).format(n);
const mark=(n,k=false)=>n===0?(k?'0.00%':money(0)):'−'+(k?n.toFixed(2)+'%':money(n));
const coverage=[],errors=[],issues=[];
async function size(browser,w) {
 const c=await browser.newContext({viewport:{width:w,height:w<600?844:960},deviceScaleFactor:1,offline:true,
   serviceWorkers:'block',reducedMotion:'reduce',hasTouch:w<680,locale:'en-US'});
 try{
 const p=await c.newPage();
 p.setDefaultTimeout(3500);
 p.on('request',r=>{if(r.url()!==url)errors.push('external or unrequested transfer')});
 p.on('pageerror',e=>errors.push(String(e).slice(0,170)));
 p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,180))});
 await p.goto(url);await p.evaluate(()=>document.fonts.ready);
 let rendered=await p.evaluate(()=>({text:document.getElementById('percent').textContent,anchors:Array.from(document.links,l=>l.href),radio:document.querySelector('input[name=case]:checked').value,decline:document.getElementById('drop').value}));
 assert.equal(rendered.text,'29.96%');
 assert.equal(rendered.radio,'B');assert.equal(rendered.decline,'30');
 for(let a of rendered.anchors){
  assert(a.startsWith('file:'));
  assert(fs.existsSync(fileURLToPath(a)));
 }
 if([1440,390,320,860].includes(w))await p.screenshot({fullPage:true,path:path.join(dir,w+'.png')});
 const states=await p.evaluate(()=>{
  const byId=id=>document.getElementById(id),text=id=>byId(id).textContent;
  const data=[];
  const faults=()=>{
   const issues=[];
   if(document.documentElement.scrollWidth>innerWidth+1)issues.push('viewport');
   for(let el of document.querySelectorAll('.cases label span, .line,.total,.impact,.ledger>div>div,.donut div,#percent,.footer,summary')){
    let rect=el.getBoundingClientRect();
    if(rect.width===0)continue;
    if(el.scrollWidth>el.clientWidth+2 || el.scrollHeight>el.clientHeight+2)issues.push('overflow '+(el.id||el.className||el.tagName));
    if(rect.left<0 || rect.right>innerWidth+1)issues.push('bounds '+el.id)
   }
   return issues
  }
  for(let mix of document.querySelectorAll('input[name=case]')){
   mix.click();
   for(let d=0; d<=50; d+=5){
    byId('drop').value=d;
    byId('drop').dispatchEvent(new Event('input',{bubbles:true}));
    let vals=Object.fromEntries('percent total hidden direct nTotal aTotal oTotal cTotal nPct aPct oPct cPct nHidden aHidden magnitude loss change left delta classes'.split(' ').map(k=>[k,text(k)]));
    data.push({key:mix.value,drop:d,vals,issues:faults()})
   }
  }
  return data;
 });
 assert.equal(states.length,33);
 for (const {key,drop,vals,issues:problems} of states){
  const q=facts.scenarios[key],a=q.outcomes;
  const loss=Number(a.combined.USD)*drop/100;
  const difference=loss-Number(facts.scenarios.A.outcomes.combined.USD)*drop/100;
  assert.equal(vals.total,money(a.combined.USD));assert.equal(vals.percent,a.combined.rounded_pct+'%');
  assert.equal(vals.hidden,money(Number(a.combined.USD)-2*q.allocations.NVDA));
  assert.equal(vals.direct,money(2*q.allocations.NVDA));
  assert.equal(vals.nHidden,money(Number(a.NVDA.USD)-q.allocations.NVDA));
  assert.equal(vals.aHidden,money(Number(a.Alphabet.USD)-q.allocations.GOOGL));
  for(let [prefix,name] of Object.entries({n:'NVDA',a:'Alphabet',o:'other_SPY_net_assets',c:'cash'})){
    assert.equal(vals[prefix+'Total'],money(a[name].USD));
    assert.equal(vals[prefix+'Pct'],a[name].rounded_pct+'%');
  }
  for(let code of ['GOOGL','GOOG'])assert(vals.classes.includes(money(a[code].USD)+' of '+code));
  assert.equal(vals.loss,mark(loss));assert.equal(vals.change,mark(loss/400,true));
  assert.equal(vals.left,money(40000-loss));assert.equal(vals.magnitude,drop+'%');
  if(difference>0)assert(vals.delta.includes(money(difference)));
  if(problems.length)issues.push({w,key,drop,problems});
 }
 await p.locator('input[value="B"]').focus();
 await p.keyboard.press('ArrowLeft');
 assert.equal(await p.locator('input:checked').getAttribute('value'),'C');
 await p.keyboard.press('Tab');
 assert.equal(await p.evaluate(()=>document.activeElement.id),'drop');
 await p.keyboard.press('Home');
 assert.equal(await p.locator('#loss').textContent(),'$0.00');
 await p.keyboard.press('ArrowRight');
 assert.equal(await p.locator('#magnitude').textContent(),'5%');
 await p.keyboard.press('Tab');
 await p.keyboard.press('Enter');
 assert.equal(await p.locator('details').evaluate(d=>d.open),true);
 assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 coverage.push({w,states:states.length,links:rendered.anchors.length,keyboard:true});
 } finally{await c.close()}
}
const widths=how==='all'?[280,320,338,339,340,360,375,385,386,390,412,430,478,525,530,531,550,600,680,681,720,768,850,858,859,860,900,975,1000,1001,1024,1161,1280,1366,1440,1920]:[390,1440,320,860];
withBrowser(async b=>{
 try{for(let w of widths)await size(b,w)}
 finally{
  const evidence={digest:digest(file),inputs:digest(path.join(__dirname,'critic/Holdings.json')),checker:digest(__filename),errors,issues,coverage,total:coverage.reduce((n,r)=>n+r.states,0)};
  fs.writeFileSync(path.join(dir,'Report.json'),JSON.stringify(evidence,null,2)+'\n',{flag:'wx'});
  console.log('windows',coverage.length,'states',evidence.total,'issues',issues.length,issues[0]||'',errors.slice(0,2));
 }
 assert.equal(issues.length,0);assert.equal(errors.length,0)
}).catch(e=>{console.error(String(e.stack||e).slice(0,560));process.exitCode=1});
