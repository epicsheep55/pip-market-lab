'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const {open,paths,hash,target}=require('./matrix.cjs');
const contrast=require('./contrast.cjs');
const html=fs.readFileSync(process.argv[2],'utf8'),prefix=process.argv[3];
assert(/^[a-zA-Z0-9_-]+$/.test(prefix));
const result={sha256:hash(html),profiles:[]};
const visible='header, .hero, .filters, #priceHint, #choose, .topLine, .keys, #chart text, #chartData, #help, .story, .two, .ideas, footer';
async function screen(browser,profile){
 const {ctx,p,events}=await open(browser,html,profile);
 const data={profile,events,states:[]};result.profiles.push(data);
 const chart=p.locator('#chart');
 if(!profile.touch){
  await p.keyboard.press('Tab');await p.keyboard.press('Enter');
  data.skip=await p.evaluate(()=>document.activeElement.id);
  await p.keyboard.press('Tab');data.next=await p.evaluate(()=>document.activeElement.id);
  data.focus=await chart.evaluate(el=>[getComputedStyle(el).outline,el.matches(':focus-visible')]);
  if(profile.forced)await p.screenshot({path:path.join(__dirname,prefix+'-forced.png'),animations:'disabled'});
  await p.evaluate(()=>scrollTo(0,0));
 }
 if(!profile.touch&&!profile.forced){
  data.contrast=await contrast(p,visible);
 }
 for(const [w,c,m] of paths){
  for(const [k,v] of [['window',w],['cost',c],['mode',m]]){
   const el=p.locator(target(k,v));if(await el.getAttribute('aria-pressed')==='true')continue;
   if(profile.touch)await el.tap();else await el.evaluate(e=>e.click());
  }
  const row=await p.evaluate(()=>{
   const q=s=>document.querySelector(s);
   const t=q('.topLine'),amount=q('#balance'),keys=q('.keys'),range=new Range();
   range.selectNodeContents(amount);
   const label=range.getBoundingClientRect(),rect=t.getBoundingClientRect();
   const current=q('[data-mode][aria-pressed=true]'),s=getComputedStyle(current);
   return {
    label:current.getAttribute('aria-label'),selected:current.dataset.mode,
    vote:q('#vote').innerText,live:q('#vote').getAttribute('aria-live'),
    visual:q('#chartData').innerText.replace(/\s+/g,' '),aria:q('#chart').getAttribute('aria-valuetext'),
    active:s.borderColor,fill:s.backgroundColor,
    vertical:{scroll:t.scrollHeight,client:t.clientHeight,overflow:getComputedStyle(t).overflowY,clearance:+(keys.getBoundingClientRect().top-label.bottom).toFixed(3)},
    width:rect.width};
  });
  row.key=[w,c,m].join('/');
  if(profile.touch){
   row.taps=[];
   const r=await chart.boundingBox();
   for(const x of [.02,.5,.99]){
    await chart.tap({position:{x:Math.floor(r.width*x),y:Math.floor(r.height*.45)}});
    row.taps.push(await chart.evaluate(el=>[+el.getAttribute('aria-valuenow'),el.getAttribute('aria-valuetext'),document.querySelector('#chartData').innerText.replace(/\s+/g,' ')]));
   }
  }
  data.states.push(row);
 }
 if(profile.width===320){
  await p.locator('[data-mode=Reset]').evaluate(e=>e.click());
  await p.screenshot({path:path.join(__dirname,prefix+'-small-loss.png'),animations:'disabled'});
  data.links=await p.locator('.ideas a').evaluateAll(nodes=>nodes.map(n=>[n.innerText,n.getBoundingClientRect().width,n.getBoundingClientRect().height]));
 }
 await ctx.close();
}
withBrowser(async browser=>{
 for(const profile of [{width:1440,height:900},{width:320,height:720},{width:390,height:844,forced:true},{width:390,height:844,touch:true}]){
  await screen(browser,profile);
  const d=result.profiles.at(-1);
  console.log(profile,d.skip,d.next,d.focus,d.states[0].vertical,d.contrast?.worst,d.contrast?.lowCount,d.contrast?.skipped);
 }
 fs.writeFileSync(path.join(__dirname,prefix+'.json'),JSON.stringify(result,null,2)+'\n',{flag:'wx'});
}).catch(e=>{console.error(e.stack.slice(0,520));process.exitCode=1});

