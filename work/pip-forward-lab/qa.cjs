const {withBrowser} = require('../pip-next-lab/lab.cjs');
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict');
const selected=process.argv[2];
const {pathToFileURL}=require('node:url');
const candidates={smoke:['testonly/standard.html','testonly/sparse.html'],a:['preview-a/Forward.html'],b:['preview-b/Forward.html'],final:['../../outputs/Pip-Forward-Check/Forward.html']};
assert.ok(Object.hasOwn(candidates,selected));
withBrowser(async browser=>{
 for(const rel of candidates[selected]){
  const url=pathToFileURL(path.resolve(rel)).href;
  for(const w of [1366,375,320]){
   const ctx=await browser.newContext({viewport:{width:w,height:w>640?910:830},locale:'en-US',colorScheme:'dark',serviceWorkers:'block'});
   const pg=await ctx.newPage(),errors=[],network=[];
   pg.setDefaultTimeout(6500);
   pg.on('pageerror',e=>errors.push(e.message.slice(0,120)));
   pg.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,100))});
   await ctx.route('**/*',r=>{if(r.request().url()===url)return r.continue();network.push(r.request().resourceType());return r.abort()});
   await pg.goto(url,{waitUntil:'domcontentloaded'});
   assert.deepEqual(errors,[]);
   const results=await pg.evaluate(()=>{
    const get=id=>document.getElementById(id);
    const model=JSON.parse(get('model').textContent);
    const check=(b,msg)=>{if(!b)throw Error(msg)};
    function viewOK(){
      check(document.body.scrollWidth<=window.innerWidth,'Layout overflow');
      check(get('bench').children.length===6,'Missing model');
      check(get('curve').querySelector('path')&& !/NaN|undefined|Infinity/.test(get('curve').innerHTML),'No curve');
      check(!/NaN|undefined|Infinity|\[object |null/.test(document.body.innerText),'Invalid value');
      check(get('curve').getBoundingClientRect().height>100,'No height');
    }
    viewOK();
    let controls=0;
    for(const o of [false,true])for(const d of [false,true]) {
      if(get('ready').checked!==o)get('ready').click();
      if(get('worse').checked!==d)get('worse').click();
      let group=model.rows.filter(v=>v.existing===o&&v.stress===d);
      for(let i=0;i<6;i++){
       document.querySelectorAll('.rowBtn')[i].click();
       const m=group[i];
       check(get('positions').children.length===m.exits,'Trade count mismatch');
       check(get('pickedNet').textContent===(m.unresolved?'Incomplete':((m.net<0?'−':'')+'$'+Math.abs(m.net).toFixed(3))),'Net mismatch');
       check(document.querySelectorAll('.rowBtn[aria-pressed=true]').length===1,'Selected count');
       controls++;
      }
      viewOK()
    }
    get('switch').click();check(get('compareRows').children.length===12,'Benchmark rows');
    get('hold').click();check(get('compareRows').children.length===7,'Hold rows');
    get('vetted').click();check(get('paired').children.length===4,'Signals');get('all').click();
    for(const e of document.querySelectorAll('details'))e.open=true;
    viewOK();
    return [controls,document.body.scrollWidth,get('n').textContent,document.querySelectorAll('a[href]').length]
   });
   assert.deepEqual(errors,[]);assert.deepEqual(network,[]);
   if(selected==='final'){
     const refs=await pg.locator('a[href]').evaluateAll(aa=>aa.map(a=>a.getAttribute('href')));
     for(const r of refs)assert.ok(/^[a-z.\-]+$/i.test(r)&&fs.existsSync(path.join(path.dirname(rel),r)));
   }
   if(w!==320 && rel===candidates[selected][0]){
      await pg.reload({waitUntil:'load'});await pg.screenshot({path:'qa-'+selected+'-'+w+'.png',fullPage:w>600,animations:'disabled'})
   }
   console.log(rel,w,results);await ctx.close()
  }
 }
}).catch(e=>{console.error(String(e).slice(0,560));process.exitCode=1})
