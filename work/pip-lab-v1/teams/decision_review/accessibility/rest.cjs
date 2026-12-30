'use strict';
const {withBrowser,open,save,contrast}=require('./run.cjs');
const output={profiles:[]};
withBrowser(async browser=>{
 const {p,ctx,events}=await open(browser,320);output.events=events;
 for(const panel of ['pools','hold']){
  await p.locator('.choices a[href="#'+panel+'"]').click();await p.locator('#'+panel).waitFor({state:'visible'});
  await p.evaluate(panel=>{
    for(const el of document.querySelectorAll('#'+panel+' details'))el.open=true;
    for(const g of document.querySelectorAll('#'+panel+' .switch,#'+panel+' #bars'))g.lastElementChild.click();
    document.activeElement.blur();window.scrollTo(0,0);
  },panel);
  await p.mouse.move(0,0);
  for(const width of [320,390,768,1440]){
   await p.setViewportSize({width,height:844});
   await p.evaluate(()=>scrollTo(0,0));
   const result=await contrast(p,'#'+panel);
   console.log(panel,width,result.sampled,result.skipped,result.worst?.ratio,result.lowCount,result.low);
   output.profiles.push({panel,width,...result});
  }
 }
 await ctx.close();save(output);
});
