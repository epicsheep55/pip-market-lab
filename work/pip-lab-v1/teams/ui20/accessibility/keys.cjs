'use strict';
const fs=require('node:fs'),path=require('node:path');
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const {createHash}=require('node:crypto');
const {read,prefix,html}=require('./inspect.cjs');
const assert=require('node:assert/strict');
const records={sha256:createHash('sha256').update(html).digest('hex'),profiles:[]};
const state=()=>{const el=document.querySelector('#chart');return {now:+el.getAttribute('aria-valuenow'),max:+el.getAttribute('aria-valuemax'),value:el.getAttribute('aria-valuetext'),tip:!document.querySelector('#tooltip').hidden}};
async function tabTo(p,selector){
 for(let count=0;count<44;count++){
  if(await p.evaluate(sel=>document.activeElement.matches(sel),selector))return;
  await p.keyboard.press('Tab');
 }
 throw Error('Could not tab to '+selector);
}
withBrowser(async browser=>{
 for(const [width,touch] of [[320,false],[1280,false],[390,true]]){
  const {ctx,p}=await read(browser,width,touch);
  const profile={width,touch,cases:[]};records.profiles.push(profile);
  if(!touch){
   await p.keyboard.press('Tab');await p.keyboard.press('Enter');
   profile.skip=await p.evaluate(()=>document.activeElement.id);assert.equal(profile.skip,'summary');
  }
  for(const key of ['vibe','breezy','jev','bees']){
   const selector='[data-case='+key+']';
   if(!touch){await tabTo(p,selector);await p.keyboard.press('Space')}
   else await p.locator(selector).tap();
   const row={key};profile.cases.push(row);
   assert.equal(await p.locator('#summary').getAttribute('data-study'),key);
   if(!touch){
    await tabTo(p,'#view');await p.keyboard.press('ArrowDown');
    row.period=await p.locator('#view').inputValue();
    assert.equal(row.period,await p.locator('#summary').getAttribute('data-period'));
    assert.equal(row.period,await p.locator('#view option').nth(1).getAttribute('value'));
   }
   if(key!=='bees'){
    if(touch)await p.locator('[data-fee=stress]').tap();
    else {await tabTo(p,'[data-fee=stress]');await p.keyboard.press('Space')}
    row.fee=await p.locator('#fees [aria-pressed=true]').getAttribute('data-fee');assert.equal(row.fee,'stress');
   } else assert(await p.locator('#fees').isHidden());
   row.announce=await p.locator('#announce').innerText();
   if(!touch){
    await tabTo(p,'#chart');
    const values=[];
    for(const press of ['Home','ArrowRight','PageUp','ArrowLeft','End','Escape']){
     await p.keyboard.press(press);
     const v=await p.evaluate(state);
     assert(v.value.includes('UTC')&&v.value.includes('$'));
     assert.equal(v.tip,press!=='Escape');
     values.push(v);
    }
    const last=values.at(-1).max;
    const s=Math.min(11,last);
    row.slider=values.map(v=>v.now);row.first=values[0].value;row.last=values.at(-1).value;
    assert.deepEqual(row.slider,[0,1,s,s-1,last,last]);
   } else {
    const target=p.locator('#chart');const rect=await target.boundingBox();
    await target.tap({position:{x:Math.floor(rect.width*.4),y:Math.floor(rect.height*.5)}});
    const v=await p.evaluate(state);
    row.touch=v;assert(v.tip&&v.now<v.max);
    await p.locator('#take').tap();assert.equal((await p.evaluate(state)).tip,false);
   }
  }
  await ctx.close();
 }
 fs.writeFileSync(path.join(__dirname,prefix+'.json'),JSON.stringify(records,null,2)+'\n',{flag:'wx'});console.log('Keyboard and touch passed, all 4 cases at 3 widths.');
}).catch(e=>{console.error(e.stack);process.exitCode=1});

