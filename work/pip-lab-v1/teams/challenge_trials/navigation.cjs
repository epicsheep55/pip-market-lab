'use strict';
const {assert,fs,path,digest,target,local,withBrowser,keyboard}=require('../profit_review/browser.cjs');
const pins=['34422ed768219dffd911726c9107aebc23dcf581a279b6d31ce79b12a26f4c83','3a68b814878a68db0fae20d2e975c06006c604cd94dc1714e03ecd728f2e39e8','56e6ec4b63ac701c416b885a21addad36b226813486404f2c5dadddd81c519fa'];
const results={task:'PIP-276',script:digest(__filename),tests:[]};
async function measure(page){
 return page.evaluate(()=>{
  const b=document.activeElement,m=document.querySelector('#matrix'),r=b.getBoundingClientRect(),z=m.getBoundingClientRect(),
   left=m.querySelector('.rowLab').getBoundingClientRect().right;
  return {selected:document.querySelector('.cell[aria-pressed=true]').dataset.r,focused:b.dataset.r,pan:m.scrollLeft,
   behindLabel:Math.max(0,Math.round(left-r.left)),beyondRight:Math.max(0,Math.round(r.right-z.right)),
   verticalOutside:r.bottom<0||r.top>innerHeight,
   centerVisible:document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===b};
 });
}
async function key(page,...keys){for(const k of keys)await page.keyboard.press(k);}
async function resize(page,width){
 await page.setViewportSize({width,height:844});
 await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
}
withBrowser(async browser=>{
 for(const pin of pins){
  const test=target('work/pip-lab-v1/proofdesk/Draft-'+pin.slice(0,12)+'.html',pin);
  const data={pin,keyboard:[],resize:[]};results.tests.push(data);
  for(const w of [320,360,390])await local(browser,test,w,844,async p=>{
   const tabs=await keyboard(p),blocked=tabs.filter(t=>!t.visible||!t.centered||!t.focusVisible||!(t.outline||t.boxShadow)).length;
   await p.click('a[href="#grid"]');await p.locator('.cell[aria-pressed=true]').focus();
   await key(p,'End','ArrowLeft','ArrowLeft','ArrowLeft','ArrowLeft');
   const ten=await measure(p);assert.equal(ten.focused,'10');
   await key(p,'End','Home');const eight=await measure(p);assert.equal(eight.focused,'8');
   data.keyboard.push({width:w,blocked,ten,eight});
   if(pin===pins.at(-1)&&w===390&&process.argv.includes('--record'))await p.screenshot({path:path.join(__dirname,'Focus-56e6ec4b63ac.png')});
  });
  await local(browser,test,540,844,async p=>{
   await p.click('a[href="#grid"]');await p.locator('.cell[aria-pressed=true]').focus();
   for(const [pick,focus] of [['Home','End'],['End','Home']]){
    await resize(p,540);await key(p,pick,'Space',focus);
    const start=await measure(p);assert(start.centerVisible);
    for(const w of [320,390,465,540]){
     await resize(p,w);const result=await measure(p);
     assert.equal(result.focused,start.focused);assert.equal(result.selected,start.selected);
     let nextKeyRestores=null;
     if(result.verticalOutside){
      await key(p,focus==='End'?'ArrowLeft':'ArrowRight');
      nextKeyRestores=(await measure(p)).centerVisible;
      await key(p,focus);
     }
     data.resize.push({width:w,...result,nextKeyRestores});
    }
   }
  });
  data.blockedTabStops=data.keyboard.reduce((n,x)=>n+x.blocked,0);
  data.blockedArrowStops=data.keyboard.flatMap(t=>[t.ten,t.eight]).filter(r=>!r.centerVisible||r.behindLabel||r.beyondRight).length;
  data.blockedResizeStops=data.resize.filter(r=>r.behindLabel||r.beyondRight).length;
  data.reflowBelowViewport=data.resize.filter(r=>r.verticalOutside).length;
  data.resizeCenterMisses=data.resize.filter(r=>!r.centerVisible).length;
  console.log(pin,data.blockedTabStops,data.blockedArrowStops,data.blockedResizeStops,data.reflowBelowViewport);
 }
 const final=results.tests.at(-1);
 assert.equal(final.blockedTabStops+final.blockedArrowStops+final.blockedResizeStops,0);
 results.utc=new Date().toISOString();
 if(process.argv.includes('--record'))fs.writeFileSync(path.join(__dirname,'Navigation.json'),JSON.stringify(results,null,2)+'\n',{flag:'wx'});
}).catch(e=>{console.error(e);process.exitCode=1});
