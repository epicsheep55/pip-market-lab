'use strict';
const {withBrowser,open,save}=require('./run.cjs');
const output={profiles:[]};
function check(panel){
 const luminance=rgb=>rgb.slice(0,3).map(x=>x/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4).reduce((s,x,i)=>s+x*[.2126,.7152,.0722][i],0);
 const channels=s=>s.match(/[\d.]+/g).map(Number);
 const walker=document.createTreeWalker(document.getElementById(panel),NodeFilter.SHOW_TEXT);
 const state={samples:0,unverified:0,lowest:null,contrastFailures:[],intersections:[]};
 const boxes=[];
 for(let t=walker.nextNode();t;t=walker.nextNode()){
  if(!t.textContent.trim())continue;
  const el=t.parentElement,s=getComputedStyle(el);
  if(!el.checkVisibility({opacityProperty:true,visibilityProperty:true}))continue;
  const r=new Range();r.selectNodeContents(t);
  const rects=Array.from(r.getClientRects()).filter(r=>r.width>1&&r.height>1);
  if(!rects.length)continue;
  const fg=channels(s.color),name=t.textContent.trim().slice(0,32);
  for(const r of rects){
   for(const b of boxes){
    const dx=Math.min(r.right,b.r.right)-Math.max(r.left,b.r.left);
    const dy=Math.min(r.bottom,b.r.bottom)-Math.max(r.top,b.r.top);
    if(dx>2&&dy>3&&name!==b.name)state.intersections.push([name,b.name,+dx.toFixed(1),+dy.toFixed(1)]);
   }
   boxes.push({r,name});
  }
  let back=null,complex=false;
  for(let a=el;a;a=a.parentElement){
   const style=getComputedStyle(a);
   if(style.backgroundImage!=='none'||Number(style.opacity)<1)complex=true;
   const rgba=channels(style.backgroundColor);
   if(rgba.length===3||rgba[3]===1){back=rgba;break}
   if(rgba[3]!==0)complex=true;
  }
  if(!back||complex||fg.length!==3){state.unverified++;continue}
  const x=luminance(fg),y=luminance(back),ratio=+((Math.max(x,y)+.05)/(Math.min(x,y)+.05)).toFixed(3);
  const min=parseFloat(s.fontSize)>=24||parseFloat(s.fontSize)>=56/3&&Number(s.fontWeight)>=700?3:4.5;
  const row={name,fg,back,ratio,min};
  state.samples++;
  if(!state.lowest||ratio<state.lowest.ratio)state.lowest=row;
  if(ratio<min)state.contrastFailures.push(row);
 }
 return state;
}
withBrowser(async browser=>{
 const {p,ctx,events}=await open(browser,320);output.events=events;
 for(const panel of ['pools','hold']){
  await p.locator('.choices a[href="#'+panel+'"]').click();await p.locator('#'+panel).waitFor({state:'visible'});
  await p.evaluate(panel=>{
   for(const d of document.querySelectorAll('#'+panel+' details'))d.open=true;
   for(const g of document.querySelectorAll('#'+panel+' .switch,#'+panel+' #bars'))g.lastElementChild.click();
  },panel);
  await p.mouse.move(0,0);
  await p.evaluate(()=>{document.activeElement.blur();scrollTo(0,0)});
  for(const width of [320,390,768,1440]){
   await p.setViewportSize({width,height:844});
   const result=await p.evaluate(check,panel);
   console.log(panel,width,result.samples,result.unverified,result.lowest?.ratio,result.contrastFailures.length,result.intersections.length,result.intersections[0]);
   output.profiles.push({panel,width,...result});
  }
 }
 await ctx.close();save(output);
});
