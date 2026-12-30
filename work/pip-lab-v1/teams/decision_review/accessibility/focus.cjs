'use strict';
const {withBrowser,open,save}=require('./run.cjs');
const {createHash}=require('node:crypto');
const hash=data=>createHash('sha256').update(data).digest('hex');
const result={rows:[],css:'@media(forced-colors:active){.switch button[aria-pressed=true]:focus-visible,.pick[aria-pressed=true]:focus-visible{outline:2px solid Highlight;outline-offset:1px;text-decoration:underline;}}'};
withBrowser(async browser=>{
 const {ctx,p,events}=await open(browser,390,844,false,true);result.events=events;
 for(const trial of [false,true]){
  if(trial)await p.addStyleTag({content:result.css});
  for(const [panel,ids] of [['pools',['poolTime','setup','cut','exitRule']],['hold',['years','longCost','remove','bars']]]){
   await p.locator('.choices a[href="#'+panel+'"]').click();await p.locator('#'+panel).waitFor({state:'visible'});
   for(const id of ids){
    const sel='#'+id+' [aria-pressed=true]',b=p.locator(sel);
    await b.evaluate(e=>{document.activeElement.blur();e.scrollIntoView({block:'center'})});
    const r=await b.boundingBox(),clip={x:Math.floor(r.x)-5,y:Math.floor(r.y)-5,width:Math.ceil(r.width)+10,height:Math.ceil(r.height)+10};
    await p.keyboard.press('Shift');
    const before=await p.screenshot({clip,animations:'disabled'});
    await b.focus();
    const after=await p.screenshot({clip,animations:'disabled'});
    const row=await b.evaluate(e=>({focusVisible:e.matches(':focus-visible'),pressed:e.getAttribute('aria-pressed'),border:getComputedStyle(e).borderWidth,outline:getComputedStyle(e).outline}));
    result.rows.push({trial,id,before:hash(before),after:hash(after),changed:!before.equals(after),...row});
   }
  }
 }
 console.log(result.rows.map(r=>[r.trial,r.id,r.focusVisible,r.changed,r.border]));
 await ctx.close();save(result);
});
