'use strict';
const {withBrowser,open,shot,save}=require('./run.cjs');
const widths=[320,330,339,340,341,349,350,351,360,375,389,390,391,400,412,480,560,640,679,680,681,689,690,691,720,768,800,879,899,900,901,920,1024,1049,1050,1051,1120,1280,1440,1600];
const data={panels:[],checks:0};
function measure(panel){
 const q=sel=>document.querySelector(sel),all=sel=>Array.from(document.querySelectorAll(sel));
 const groups=panel==='pools'?['poolTime','setup','cut','exitRule']:['years','longCost','remove','bars'];
 const out={width:innerWidth,states:0,minTarget:Infinity,overflow:0,issues:{},markerClearance:null,example:null};
 let id='';
 function issue(name,item){
  if(!(name in out.issues))out.issues[name]={id,item,count:0};
  out.issues[name].count++;
 }
 const root=q('#'+panel);
 for(const d of root.querySelectorAll('details'))d.open=true;
 function checkState(chain){
  id=chain.join('/');out.states++;
  const overflow=document.documentElement.scrollWidth-document.documentElement.clientWidth;
  out.overflow=Math.max(out.overflow,overflow);
  if(overflow>1)issue('overflow',overflow);
  for(const el of root.querySelectorAll('button,input[type=range],summary')){
   const b=el.getBoundingClientRect();
   if(b.width<=1)continue;
   const min=Math.min(b.width,b.height);
   if(!el.matches('summary'))out.minTarget=Math.min(out.minTarget,min);
   if(min<24)issue('small-target',el.textContent.slice(0,22));
   if(el.scrollWidth-el.clientWidth>1||el.scrollHeight-el.clientHeight>2)issue('control-clipped',el.textContent.slice(0,40));
  }
  for(const el of root.querySelectorAll('.lane,.axis,.big,.cell,.tile,.ledger>div,.bar,.scale,.switch,.key,.ticks,.slider,.label')){
   if(el.clientWidth&&el.scrollWidth-el.clientWidth>1&&getComputedStyle(el).overflowX!=='visible')issue('clip',el.className);
  }
  const boxes=Array.from(root.querySelectorAll('.lane,.axis,.ledger>div,.pick,.slider,.ticks,.pairs,.key,.row,.switch,.marks,.cell,.tile'));
  for(const box of boxes){
   const siblings=Array.from(box.children).map(el=>el.getBoundingClientRect()).filter(r=>r.width>1&&r.height>1);
   for(let i=0;i<siblings.length;i++)for(let j=0;j<i;j++){
    const a=siblings[i],b=siblings[j];
    if(Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>1&&Math.min(a.right,b.right)-Math.max(a.left,b.left)>1)issue('labels-overlap',box.className);
   }
  }
  if(panel==='pools'){
   for(const lane of all('#lines .lane')){
    const marks=Array.from(lane.querySelectorAll('.marker')).map(e=>e.getBoundingClientRect());
    if(marks.length===2){
     const gap=+(marks[1].left-marks[0].right).toFixed(2);
     if(out.markerClearance===null||gap<out.markerClearance){
       out.markerClearance=gap;out.example=[id,lane.innerText.replace(/\s+/g,' ')];
     }
     if(gap<-.25)issue('markers-overlap',[gap,lane.innerText.replace(/\s+/g,' ')]);
    }
    const left=lane.firstElementChild.getBoundingClientRect(),right=lane.lastElementChild.getBoundingClientRect();
    if(marks.some(b=>b.left<left.right||b.right>right.left))issue('marker-touches-label',lane.innerText.slice(0,24));
   }
  }
 }
 function walk(n,chain){
  if(n===groups.length)return checkState(chain);
  for(const el of all('#'+groups[n]+' button')){
   if(el.getAttribute('aria-pressed')!=='true')el.click();
   walk(n+1,[...chain,el.dataset.v]);
  }
 }
 walk(0,[]);return out;
}
withBrowser(async browser=>{
 const {p,ctx,events}=await open(browser,320);data.events=events;
 for(const panel of ['pools','hold']){
  if(panel==='hold')await p.locator('.choices a[href="#hold"]').click();
  await p.locator('#'+panel).waitFor({state:'visible'});
  const set={panel,rows:[]};data.panels.push(set);
  for(const width of widths){
   await p.setViewportSize({width,height:844});
   const record=await p.evaluate(measure,panel);
   set.rows.push(record);data.checks+=record.states;
   if([320,390,768,1440].includes(width))await shot(p,'#'+panel,panel+'-'+width);
  }
  console.log(panel,set.rows.map(r=>[r.width,Object.keys(r.issues),r.overflow,r.markerClearance]).filter(x=>x[1].length).slice(0,8),set.rows[0]);
 }
 await ctx.close();save(data);console.log(data.checks,events);
});
