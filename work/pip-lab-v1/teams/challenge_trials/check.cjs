'use strict';
// PIP-276. All expected amounts come from pilot_math, keyed by workload and counts.
// No site server, saved profiles, data uploads, income feeds or live forms.
const {assert,fs,path,digest,target,local,links,withBrowser,measures,keyboard}=require('../profit_review/browser.cjs');
const pin='5c5eaba7152238a97eb61cc5674180994648f5721068b5e899656de756d1bf54';
const accepted=process.argv.slice(2).find(a=>/^[a-f0-9]{64}$/.test(a))||pin;
const draft='work/pip-lab-v1/proofdesk/Draft-'+accepted.slice(0,12)+'.html';
const test=target(draft,accepted);
const truthFile=path.join(__dirname,'../pilot_math/Reference.json');
const reference=digest(truthFile);
assert.equal(reference,'04a312a690be51da457925498da84bf0f08e0416a728e5282bf497abbb0c55ee');
const {rows}=JSON.parse(fs.readFileSync(truthFile,'utf8'));
const patterns={'6/6/0.3':'persistent','3/3/1':'short','6/6/2':'full','6/5/2':'nonpayer'};
const scenario=r=>[patterns[[r.active,r.paying,r.starts].join('/')],r.n,r.treatment_pct].join('-');
const expected=new Map(rows.map(r=>[scenario(r),r]));
assert.equal(expected.size,120);
const num=(v,p=0)=>new Intl.NumberFormat('en-US',{minimumFractionDigits:p,maximumFractionDigits:p}).format(v);
const usd=x=>(x<0?'−':'')+'$'+num(Math.abs(x),2);
const pp=x=>(x>0?'+':'')+num(x,3)+' pp';
const margin=(r)=>r.lower_surplus-4000;
function check(d){
 const r=expected.get(d.key);assert(r,d.key);
 const extra=r.treatment_count-r.control_count;
 const lo=r.n*r.lower_pp/100;
 assert.deepEqual(d.labels,[num(r.control_count),num(r.treatment_count),usd(r.point_surplus),usd(r.lower_surplus),
  num(2*r.active*r.n),num(r.hours,r.hours%1?1:0),usd(r.gross_required_per_payer)],d.key);
 assert.deepEqual(d.money,[[pp(r.point_pp),pp(r.lower_pp)], [usd(r.point_contribution),usd(r.lower_contribution)],
   [usd(r.point_fee),usd(r.lower_fee)],[usd(r.point_cash),usd(r.lower_cash)],
   [usd(-r.labor),usd(-r.labor)], [usd(r.point_surplus),usd(r.lower_surplus)]],d.key);
 assert(d.tip.includes(usd(r.lower_surplus))&&d.tip.includes(num(r.n)+' per version')&&d.tip.includes(r.treatment_pct+'% paying'));
 assert.equal(d.active,1);assert.equal(d.focusKey,d.key);
 assert.equal(d.flag,r.lower_passes?'hit':r.lower_surplus<0?'neg':'miss');
 assert.equal(d.cell.startsWith('✓'),r.lower_passes);assert.equal(d.cell.startsWith('−'),r.lower_surplus<0);
 assert(d.status.includes(usd(Math.abs(margin(r)))));assert.equal(d.status.includes('Clears'),r.lower_passes);
 assert(d.reason.includes(num(r.extra_required_lower)+' extra first payments'));
 assert(d.reason.includes(num(Math.abs(extra))+(extra<0?' fewer':' extra')));
 assert(d.note.includes(r.extra_required+' extra payments')&&d.note.includes(r.extra_required_lower+' on the stricter rule'));
 assert(d.timing.includes('serve '+r.active+' clients')&&d.timing.includes('collect from '+r.paying));
 assert(d.timing.includes('first two months bring in $0')&&d.timing.includes('10 hours'));
 assert(d.lowerHow.startsWith(num(Math.abs(lo),2)+(lo<0?' fewer':' extra')));
 assert.equal(d.edge,d.key==='full-5000-13');
 if(accepted!==pin){
  assert(d.selected.includes(num(r.n)+' per version')&&d.selected.includes(r.treatment_pct+'% paying')&&d.selected.includes(usd(r.lower_surplus)));
  assert(d.assignments.includes(num(2*r.n)+' new trials')&&d.assignments.includes(num(r.control_count)+' payments')&&d.assignments.includes('gets '+num(r.treatment_count)+'.'));
 }
 if(d.edge)assert(d.warning.includes('$3,943.18')&&d.warning.includes('$4,043.63'));
 if(r.treatment_pct<=10)assert(r.point_fee===0&&r.lower_fee===0&&r.lower_surplus===-r.labor);
 assert.equal(r.lower_passes,extra>=r.extra_required_lower);
 assert.equal(r.point_passes,extra>=r.extra_required);
}
function readStates(){
 const q=s=>document.querySelector(s),by=s=>document.getElementById(s).textContent;
 const list=[],bad=[];
 for(const mode of ['persistent','short','full','nonpayer']){
  q('#mode').value=mode;q('#mode').dispatchEvent(new Event('change'));
  for(const b of document.querySelectorAll('#matrix button')){
   b.click();
   const key=[mode,q('#size').value,q('#rate').value].join('-');
   const pressed=q('#matrix button[aria-pressed=true]');
   list.push({key,labels:['oldCount','newCount','point','lower','trials','hours','fee'].map(by),
    money:[...document.querySelectorAll('#steps tr')].map(row=>[...row.querySelectorAll('td')].map(e=>e.textContent)),
    tip:b.getAttribute('aria-label'),active:document.querySelectorAll('#matrix button[aria-pressed=true]').length,
    focusKey:[mode,pressed.dataset.n,pressed.dataset.r].join('-'),flag:b.classList[1],cell:b.textContent,
    status:by('status'),reason:by('reason'),note:by('feeNote'),timing:by('timing'),lowerHow:by('lowerHow'),
    edge:!q('#knife').hidden,warning:by('knife'),selected:q('#picked')?.textContent,assignments:q('#assignments')?.textContent});
   if(document.documentElement.scrollWidth>innerWidth+1)bad.push([key,'page overflow']);
   for(const e of [b,...document.querySelectorAll('td,.huge,dd')]){
    const range=new Range();range.selectNodeContents(e);
    if(e.scrollWidth>e.clientWidth+1||range.getClientRects().length>1)bad.push([key,e.textContent]);
   }
  }
 }
 return {list,bad};
}
async function pan(page,width){
 await page.click('a[href="#grid"]');
 const zone=page.locator('#matrix');
 const state=await zone.evaluate(e=>({max:e.scrollWidth-e.clientWidth,root:document.documentElement.scrollWidth}));
 assert.equal(state.root,width);
 const failures=[];
 const steps=['End','ArrowLeft','ArrowLeft','ArrowLeft','ArrowLeft','ArrowLeft','End','Home','ArrowRight','ArrowRight','ArrowRight','ArrowRight','ArrowRight'];
 await page.locator('button.cell[aria-pressed=true]').focus();
 for(const [i,key] of ['focus',...steps].entries()){
  if(i)await page.keyboard.press(key);
  const result=await zone.evaluate(e=>{
   const cell=document.activeElement,r=cell.getBoundingClientRect(),sticky=e.querySelector('.rowLab').getBoundingClientRect(),m=e.getBoundingClientRect();
   const hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
   return {rate:cell.dataset.r,left:e.scrollLeft,centerVisible:hit===cell,
    clipped:Math.max(0,Math.round(Math.max(sticky.right-r.left,r.right-m.right)))};
  });
  if(!result.centerVisible||result.clipped>1)failures.push({i,key,...result});
 }
 const userPicks=[];
 if(width<=465){
  for(const rate of [8,15,8]){
   const offset=rate===8?0:state.max;
   await zone.evaluate((e,x)=>{e.scrollLeft=x},offset);
   const cell=page.locator('button.cell[data-n="5000"][data-r="'+rate+'"]');
   await cell.tap();
   const key='persistent-5000-'+rate;
   assert.equal(await page.getAttribute('body','data-selection'),key);
   if(accepted!==pin)assert((await page.innerText('#picked')).includes(usd(expected.get(key).lower_surplus)));
   assert.equal(await page.evaluate(()=>window.scrollX),0);
   userPicks.push(rate);
  }
 }
 return {maxPanPx:state.max,edgeTaps:userPicks,keyboardStops:steps.length+1,hiddenCenters:failures.filter(t=>!t.centerVisible).length,clippedStops:failures.length,
  ...(failures.length?{examples:[failures.find(t=>!t.centerVisible)||failures[0],failures.find(t=>t.key==='Home')].filter(Boolean)}:{})};
}
const output={task:'PIP-276',role:'challenge_trials',draft,sha256:accepted,reference_sha256:reference,
 test_sha256:digest(__filename),browser_helper_sha256:digest(require.resolve('../profit_review/browser.cjs')),
 assumptions:'Fictional trials. One reference per combination. No measured revenue, leads or contacts.',
 counts:{unique:expected.size,point:rows.filter(r=>r.point_passes).length,strict:rows.filter(r=>r.lower_passes).length,
 nullOrWorse:rows.filter(r=>r.treatment_pct<=10).length},
 first13PercentPass:{},viewports:[]};
for(const m of Object.values(patterns)){
 const ref=rows.filter(r=>scenario(r).startsWith(m+'-')&&r.treatment_pct===13).sort((a,b)=>a.n-b.n);
 output.first13PercentPass[m]=['point_passes','lower_passes'].map(k=>ref.find(r=>r[k]).n);
}
withBrowser(async browser=>{
 output.chrome=browser.version();
 for(const width of [320,360,390,465,530,531,640,780,781,986,1260]) {
  const item=await local(browser,test,width,844,async page=>{
   const checked=await links(page,test);
   assert.equal(checked.length,8);assert(checked.every(q=>q.path.startsWith('work/pip-lab-v1/')));
   if(!output.destinations)output.destinations=checked.map(t=>t.hash?'#'+t.hash:t.path);
   const order=await keyboard(page);
   assert(order.every(t=>t.visible&&t.centered&&t.focusVisible&&(t.outline||t.boxShadow)));
   const selected=()=>page.getAttribute('body','data-selection');
   assert.equal(await selected(),'persistent-2000-13');
   const panTest=await pan(page,width);
   await page.click('#reset');
   await page.locator('button.cell[aria-pressed=true]').focus();
   for(const k of ['End','Enter'])await page.keyboard.press(k);
   assert.equal(await selected(),'persistent-20000-15');
   for(const k of ['Home','ArrowRight','ArrowDown','Space'])await page.keyboard.press(k);
   assert.equal(await selected(),'persistent-2000-10');
   for(const k of ['ArrowLeft','ArrowUp','Space'])await page.keyboard.press(k);
   assert.equal(await selected(),'persistent-500-8');
   for(const [button,id] of [['thin','full-5000-13'],['doubt','nonpayer-5000-13'],['reset','persistent-2000-13']]){
    await page.click('#'+button);assert.equal(await selected(),id);assert.equal(await page.innerText('#lower'),usd(expected.get(id).lower_surplus));
   }
   await page.selectOption('#mode','full');await page.selectOption('#size','5000');await page.selectOption('#rate','15');
   assert.equal(await selected(),'full-5000-15');
   await page.click('a[href="#grid"]');
   const pick=page.locator('button.cell[data-n="5000"][data-r="13"]');
   await page.locator('#matrix').evaluate(e=>e.scrollLeft=e.scrollWidth-e.clientWidth);
   if(width<=465)await pick.tap();else await pick.click();
   assert.equal(await selected(),'full-5000-13');
   const ui=await page.evaluate(()=>{
    const q=s=>document.querySelector(s);
    const visible=e=>{const r=e.getBoundingClientRect();return r.height>0&&r.bottom>0&&r.top<innerHeight};
    return {matrixPx:parseFloat(getComputedStyle(q('button.cell')).fontSize),countsRendered:q('#newCount').getClientRects().length>0||!!q('#assignments')?.getClientRects().length,
      exactInView:[...document.querySelectorAll('body *')].some(e=>e.children.length===0&&e.textContent.includes('$4,043.63')&&visible(e))};
   });
   const {list,bad}=await page.evaluate(readStates);assert.equal(new Set(list.map(r=>r.key)).size,120);
   for(const d of list)check(d);
   assert.deepEqual(bad,[]);
   await page.evaluate(()=>{for(const e of document.querySelectorAll('details'))e.open=true});
   const m=await measures(page);assert.deepEqual(m.issues,[]);
   return {width,states:list.length,tabStops:order.length,pageOrAmountOverflow:bad.length+m.issues.length,...ui,panTest};
  });
  output.viewports.push(item);
 }
 assert.equal(digest(truthFile),reference);assert.equal(digest(test.p),accepted);
 output.events={unapprovedPageRequests:0,websockets:0,popups:0,downloads:0,dialogs:0,consoleOrPageErrors:0};
 output.utc=new Date().toISOString();
 output.findings={hiddenCenterStops:output.viewports.reduce((n,w)=>n+w.panTest.hiddenCenters,0),
  clippedStops:output.viewports.reduce((n,w)=>n+w.panTest.clippedStops,0),
  smallTextWidths:output.viewports.filter(w=>w.matrixPx<11).map(w=>w.width),
  missingCountsWidths:output.viewports.filter(w=>!w.countsRendered).map(w=>w.width),
  exactNotInViewWidths:output.viewports.filter(w=>!w.exactInView).map(w=>w.width)};
 const encoded=JSON.stringify(output,null,2)+'\n';
 if(process.argv.includes('--record'))fs.writeFileSync(path.join(__dirname,'Receipt-'+accepted.slice(0,12)+'.json'),encoded,{flag:'wx'});
 console.log(accepted,output.findings);
}).catch(e=>{console.error(e);process.exitCode=1});
