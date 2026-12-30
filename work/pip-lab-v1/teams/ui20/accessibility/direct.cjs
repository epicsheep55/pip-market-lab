'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {createHash}=require('node:crypto');
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const {prefix,html}=require('./inspect.cjs');
const report={sha256:createHash('sha256').update(html).digest('hex'),direct:'#bees',profiles:[],failures:[]};
const keys=['total','breezy','bizzy','boozy'],rules=['fixed_1','fixed_2','fixed_5','trail_1'];
const missing=new Set(['total/fixed_5','breezy/fixed_2','breezy/fixed_5','bizzy/fixed_5']);
const lum=css=>css.match(/[\d.]+/g).slice(0,3).map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((sum,n,i)=>sum+[.2126,.7152,.0722][i]*n,0);
const ratio=(a,b)=>+((Math.max(lum(a),lum(b))+.05)/(Math.min(lum(a),lum(b))+.05)).toFixed(3);
const save=()=>fs.writeFileSync(path.join(__dirname,prefix+'.json'),JSON.stringify(report,null,2)+'\n',{flag:'wx'});
async function reach(page,selector,rev){
 for(let i=0;i<30;i++){
  if(await page.evaluate(sel=>document.activeElement.matches(sel),selector))return true;
  await page.keyboard.press(rev?'Shift+Tab':'Tab');
 }
 return false;
}
async function audit(browser,width,touch,forced){
 const ctx=await browser.newContext({viewport:{width,height:844},offline:true,serviceWorkers:'block',reducedMotion:'reduce',colorScheme:'dark',isMobile:touch,hasTouch:touch,forcedColors:forced?'active':'none'});
 const page=await ctx.newPage(),url='https://study.invalid/report.html';
 const data={width,touch,forced,states:[],peak:[],requests:0,errors:0};
 report.profiles.push(data);
 let sent=false;
 const fail=(state,reason)=>report.failures.push({width,touch,forced,state,reason});
 await ctx.route('**/*',r=>{
  if(!sent&&r.request().url().split('#')[0]===url){sent=true;return r.fulfill({contentType:'text/html; charset=utf-8',body:html})}
  data.requests++;return r.abort();
 });
 page.on('pageerror',()=>data.errors++);
 page.setDefaultTimeout(4000);
 await page.goto(url+'#bees');await page.evaluate(()=>document.fonts.ready);
 data.initial=await page.evaluate(()=>({
  hash:location.hash,study:document.querySelector('#summary').dataset.study,
  case:document.querySelector('#cases [aria-pressed=true]')?.dataset.case,
  series:document.querySelector('#view').value,rule:document.querySelector('#exitRules [aria-pressed=true]')?.dataset.rule,
  feesHidden:document.querySelector('#fees').hidden,peak:!document.querySelector('#peakBoard').hidden,
  exits:!document.querySelector('#exitExperiment').hidden,live:!!document.querySelector('#exitResult').closest('[aria-live=polite][aria-atomic=true]')
 }));
 if(JSON.stringify(data.initial)!==JSON.stringify({hash:'#bees',study:'bees',case:'bees',series:'total',rule:'fixed_1',feesHidden:true,peak:true,exits:true,live:true}))fail('initial','unexpected deep link defaults');
 const buttons=page.locator('#exitRules button');
 data.controls=await buttons.evaluateAll(els=>els.map(el=>({key:el.dataset.rule,text:el.innerText,w:el.offsetWidth,h:el.offsetHeight})));
 if(data.controls.length!==4||data.controls.some(c=>!c.text||c.h<24||c.w<24))fail('rules','targets');
 data.accessible=await page.locator('#exitRules').ariaSnapshot();
 if(!data.accessible.includes('First exit condition'))fail('rules','missing group name');
 for(const key of keys){
  const selector='[data-peak="'+key+'"]';
  if(touch)await page.locator(selector).tap();
  else {
   assert(await reach(page,selector,key!=='total'),'tab to '+key);
   await page.keyboard.press('Enter');
  }
  const peak=await page.evaluate(()=>{
   const row=document.querySelector('[data-peak][aria-pressed=true]'),s=getComputedStyle(row);
   return {key:row.dataset.peak,count:document.querySelectorAll('[data-peak][aria-pressed=true]').length,
   select:document.querySelector('#view').value,focus:row===document.activeElement,visible:row.matches(':focus-visible'),
   ring:s.outline,stroke:s.borderColor,fill:s.backgroundColor,subject:document.querySelector('#exitSubject').textContent};
  });
  data.peak.push(peak);
  if(peak.count!==1||peak.key!==key||peak.select!==key||(!touch&&(!peak.focus||!peak.visible||peak.ring.includes('none'))))fail(key,'series focus or selection');
  for(const rule of rules){
   const sel='[data-rule="'+rule+'"]',id=key+'/'+rule;
   if(touch)await page.locator(sel).tap();
   else {assert(await reach(page,sel,false),'tab to '+id);await page.keyboard.press(rule==='fixed_2'||rule==='trail_1'?'Space':'Enter')}
   const row=await page.evaluate(()=>{
    const q=s=>document.querySelector(s),b=q('#exitRules [aria-pressed=true]'),s=getComputedStyle(b),r=b.getBoundingClientRect();
    const hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
    const result=q('#exitResult').innerText;
    return {rule:b.dataset.rule,count:document.querySelectorAll('#exitRules [aria-pressed=true]').length,
      series:q('#view').value,focus:b===document.activeElement,visible:b.matches(':focus-visible'),exposed:!!hit&&b.contains(hit),
      ring:s.outline,offset:s.outlineOffset,stroke:s.borderColor,fill:s.backgroundColor,
      overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth,
      clip:[...document.querySelectorAll('#exitRules button,#exitResult div,#exitResult strong,.beeLine')].some(el=>el.scrollWidth>el.clientWidth+1),
      text:result.replace(/\s+/g,' '),unknown:result.includes('Unknown'),
      how:q('#exitHow').innerText,desc:q('#exitVerdict').innerText.slice(0,70)};
   });
   if(!forced)row.cue=ratio(row.stroke,row.fill);
   if(row.rule!==rule||row.count!==1||row.series!==key)fail(id,'selection');
   if(row.overflow>1||row.clip||!row.exposed)fail(id,'layout');
   if(!touch&&(!row.focus||!row.visible||row.ring.includes('none')))fail(id,'focus');
   if(!forced&&row.cue<3)fail(id,'border contrast');
   if(row.unknown!==missing.has(id)||!row.how||!row.desc)fail(id,'outcome or guidance');
   data.states.push(row);
   if(key==='breezy'&&rule==='fixed_5')await page.locator('#exitExperiment').screenshot({path:path.join(__dirname,prefix+'-'+width+(forced?'-forced':'')+'.png')});
  }
 }
 const details=page.locator('.exitNote');
 if(touch)await details.locator('summary').tap();
 else {assert(await reach(page,'.exitNote summary',false));await page.keyboard.press('Enter')}
 data.expanded=await details.locator('p').isVisible();
 if(!data.expanded)fail('details','disclosure');
 if(data.errors||data.requests)fail('context','unexpected request or browser error');
 console.log(width,touch,forced,data.initial.study,data.states.length,'checks, cumulative failures',report.failures.length);
 await ctx.close();
}
withBrowser(async browser=>{
 for(const row of [[320,false,false],[390,true,false],[1280,false,false],[390,false,true]])await audit(browser,...row);
 save();console.log(report.failures.slice(0,8));if(report.failures.length)process.exitCode=1;
}).catch(e=>{console.error(e.stack);process.exitCode=1});

