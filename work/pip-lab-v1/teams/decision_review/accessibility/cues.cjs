'use strict';
const {withBrowser,open,shot,save}=require('./run.cjs');
const lum=css=>css.match(/[\d.]+/g).slice(0,3).map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((sum,n,i)=>sum+[.2126,.7152,.0722][i]*n,0);
const ratio=(a,b)=>+((Math.max(lum(a),lum(b))+.05)/(Math.min(lum(a),lum(b))+.05)).toFixed(3);
function style(el){
 const s=getComputedStyle(el);
 return {fg:s.color,bg:s.backgroundColor,parent:getComputedStyle(el.parentElement).backgroundColor,border:s.borderColor,shadow:s.boxShadow,
  active:el.matches(':focus-visible'),outline:s.outline,offset:s.outlineOffset};
}
withBrowser(async browser=>{
 const result={profiles:[]};
 for(const forced of [false,true]){
  const {ctx,p,events}=await open(browser,390,844,false,forced);
  const profile={forced,events,checks:[]};result.profiles.push(profile);
  await p.keyboard.press('Tab');
  for(const [panel,selectors] of [['pools',['#poolTime','#setup','#cut','#exitRule']],['hold',['#years','#longCost','#remove','#bars']]]){
   if(panel==='hold')await p.locator('.choices a[href="#hold"]').click();
   await p.locator('#'+panel).waitFor({state:'visible'});
   for(const sel of selectors){
    const el=p.locator(sel+' [aria-pressed=true]');
    await p.keyboard.press('Tab');await p.evaluate(()=>document.activeElement.blur());
    const before=await el.evaluate(style);
    await el.focus();await p.keyboard.press('Shift');
    const after=await el.evaluate(style);
    const row={sel,before,after,focusChange:['outline','offset','shadow','border','bg','fg'].some(k=>before[k]!==after[k])};
    if(!forced){
     const adjacent=sel==='#bars'?'rgb(16, 25, 30)':before.parent;
     const cue=sel==='#bars'?before.border:before.shadow;
     row.contrast={fill:ratio(before.bg,adjacent),edge:ratio(cue,adjacent),edgeToFill:ratio(cue,before.bg)};
    }
    profile.checks.push(row);
    if(sel==='#setup'||sel==='#bars')await shot(p,sel,sel.slice(1)+(forced?'-forced':'-dark'));
   }
   if(!forced)await shot(p,'#'+panel,panel);
  }
  console.log(forced,profile.checks.map(r=>[r.sel,r.after.active,r.focusChange,r.contrast?.edge,r.contrast?.fill]));
  await ctx.close();
 }
 save(result);
});
