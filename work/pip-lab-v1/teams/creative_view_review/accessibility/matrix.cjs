'use strict';
// Self-contained report only. No live origin, private assets, downloads or external requests.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {createHash}=require('node:crypto');
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const {series}=require('./Anchors.json');
const hash=data=>createHash('sha256').update(data).digest('hex');
const windows=['later','early'],costs=['standard','stress'],modes=['Keep','Replace','Reset','Hold','BTC'];
const ids=['window','cost','mode'];
const paths=windows.flatMap(w=>costs.flatMap(c=>modes.map(m=>[w,c,m])));
const profiles=[{width:320,height:720},{width:390,height:844,touch:true},{width:1280,height:800},{width:390,height:844,forced:true}];
const target=(name,value)=>'button[data-'+name+'="'+value+'"]';
const stamp=()=>new Date().toISOString();
async function open(browser,html,profile){
 const {width,height,touch=false,forced=false}=profile;
 const ctx=await browser.newContext({viewport:{width,height},hasTouch:touch,isMobile:touch,
    offline:true,serviceWorkers:'block',acceptDownloads:false,deviceScaleFactor:1,locale:'en-US',
    forcedColors:forced?'active':'none',colorScheme:'dark',reducedMotion:'reduce'});
 const p=await ctx.newPage();p.setDefaultTimeout(3000);
 const local='https://study.invalid/creative.html',events={blocked:0,errors:0};
 let served=false;
 await ctx.route('**/*',r=>{
   if(!served&&r.request().isNavigationRequest()&&r.request().url()===local){
     served=true;return r.fulfill({contentType:'text/html; charset=utf-8',body:html});
   }
   events.blocked++;return r.abort();
 });
 await ctx.routeWebSocket('**/*',async r=>{events.blocked++;await r.close()});
 p.on('pageerror',()=>events.errors++);
 p.on('console',msg=>{if(msg.type()==='error')events.errors++});
 await p.goto(local);await p.evaluate(()=>document.fonts.ready);
 return {ctx,p,events};
}
async function tab(p,sel){
 for(let n=0;n<50;n++){
  const info=await p.evaluate(query=>{
   const el=document.activeElement;
   if(el.matches(query))return 0;
   return el.compareDocumentPosition(document.querySelector(query))&2?-1:1;
  },sel);
  if(info===0)return true;
  await p.keyboard.press(info===-1?'Shift+Tab':'Tab');
 }
 return false;
}
async function ui(browser,html,profile,choices=paths){
 const {ctx,p,events}=await open(browser,html,profile);
 const rows=[],issues=[];
 const push=(name,key)=>issues.push({name,key});
 try{
  const initial=await p.evaluate(()=>['window','cost','mode'].map(k=>document.querySelector('[data-'+k+'][aria-pressed="true"]')?.dataset[k]).join('/'));
  if(initial!=='later/standard/Keep')push('default',initial);
  for(const choice of choices){
   const key=choice.join('/'),data=series[key];
   for(const [i,name] of ids.entries()){
    const sel=target(name,choice[i]),btn=p.locator(sel);
    if(await btn.getAttribute('aria-pressed')==='true')continue;
    if(profile.touch)await btn.tap();
    else {
     if(!await tab(p,sel)){push('keyboard-unreachable',key);continue}
     await p.keyboard.press(name==='cost'?'Space':'Enter');
     if(!await btn.evaluate(el=>el===document.activeElement&&el.matches(':focus-visible')))push('focus-loss',key);
    }
   }
   const row=await p.evaluate(()=>{
    const find=id=>document.getElementById(id);
    const controls=Array.from(document.querySelectorAll('button[data-window],button[data-cost],button[data-mode]'));
    const chart=find('chart');
    return {
     selected:['window','cost','mode'].map(k=>Array.from(document.querySelectorAll('button[data-'+k+'][aria-pressed=true]')).map(b=>b.dataset[k]).join('+')).join('/'),
     overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth,
     clipped:controls.some(b=>b.scrollWidth>b.clientWidth+1||b.scrollHeight>b.clientHeight+1),
     minimum:Math.min(...controls.map(b=>Math.min(b.offsetHeight,b.offsetWidth))),
     name:chart.getAttribute('aria-label'),role:chart.getAttribute('role'),max:+chart.getAttribute('aria-valuemax'),
     balance:find('balance')?.innerText,sales:find('sales')?.innerText,net:find('net')?.innerText
    };
   });
   if(row.selected!==key)push('selected',key);
   if(row.clipped||row.overflow>1||row.minimum<24)push('reflow',key);
   if(row.role!=='slider'||!row.name||row.max!==data.days-1)push('chart-semantics',key);
   if(!profile.touch){
    if(!await tab(p,'#chart'))push('chart-unreachable',key);
    row.points=[];
    for(const [press,expected] of [['Home',0],['ArrowRight',1],['End',data.days-1],['ArrowLeft',data.days-2]]){
     await p.keyboard.press(press);
     const v=await p.locator('#chart').evaluate(el=>[Number(el.getAttribute('aria-valuenow')),el.getAttribute('aria-valuetext')]);
     if(v[0]!==expected||!v[1])push('slider-position',key);
     row.points.push(v);
    }
    if(new Set(row.points.map(p=>p[1])).size!==4)push('stale-date',key);
    await p.keyboard.press('Escape');
   }
   rows.push(row);
  }
  return {profile,initial,events,rows,issues};
 }finally{await ctx.close()}
}
function mock(stale=false){
 const groups=[windows,costs,modes].map((values,i)=>values.map(v=>'<button data-'+ids[i]+'="'+v+'">'+v+'</button>').join('')).join('<br>');
 return '<!doctype html><html lang=en><meta name=viewport content="width=device-width,initial-scale=1"><style>body{margin:6px}button{min-height:40px}button:focus-visible{outline:2px solid blue}</style><h1>Synthetic check</h1>'+groups+
 '<div id="chart" tabindex="0" role="slider" aria-label="Indexed test data" aria-valuemin="0">Synthetic slider</div><script>'+
 'const chart=document.querySelector("#chart"),keys=["window","cost","mode"],selected=["later","standard","Keep"];let i=0;'+
 'function draw(){document.querySelectorAll("button").forEach(b=>b.setAttribute("aria-pressed",String(keys.some((k,j)=>b.dataset[k]===selected[j]))));const max=selected[0]==="early"?1460:1064;chart.setAttribute("aria-valuemax",max);chart.setAttribute("aria-valuenow",i);chart.setAttribute("aria-valuetext","Synthetic date "+'+(stale?'0':'i')+')}'+
 'document.querySelectorAll("button").forEach(b=>b.onclick=()=>{keys.forEach((k,j)=>{if(b.dataset[k])selected[j]=b.dataset[k]});i=0;draw()});chart.onkeydown=e=>{if(e.key==="Home")i=0;if(e.key==="End")i=Number(chart.getAttribute("aria-valuemax"));if(e.key==="ArrowLeft")i--;if(e.key==="ArrowRight")i++;draw()};draw()</script>';
}
module.exports={open,paths,ui,profiles,target,hash};
if(require.main===module)withBrowser(async browser=>{
 const [file,prefix]=process.argv.slice(2);
 assert(/^[a-zA-Z0-9_-]+$/.test(prefix));
 const self=file==='--self-test',html=self?mock():fs.readFileSync(file,'utf8');
 const receipt={synthetic:self,created:stamp(),sha256:hash(html),browser:browser.version(),profiles:[]};
 for(const profile of self?[profiles[0],profiles[1]]:profiles){
  const result=await ui(browser,html,profile);
  receipt.profiles.push(result);console.log(profile.width,result.rows.length,result.issues.slice(0,3));
 }
 if(self){
  receipt.broken=await ui(browser,mock(true),profiles[0],[paths[0]]);
  assert(receipt.broken.issues.some(i=>i.name==='stale-date'));
 }
 fs.writeFileSync(path.join(__dirname,prefix+'.json'),JSON.stringify(receipt,null,2)+'\n',{flag:'wx'});
 assert(receipt.profiles.every(r=>!r.issues.length&&!r.events.blocked&&!r.events.errors));
}).catch(e=>{console.error(e.stack?.slice(0,650));process.exitCode=1});
