'use strict';
const {withBrowser,open,save,contrast,assert}=require('./run.cjs');
const summary={profiles:[],failures:[]};
async function examine(browser,width,touch=false,forced=false){
 const {p,ctx,events}=await open(browser,width,844,touch,forced);
 const result={width,touch,forced,events,activations:[],ranges:[],text:[]};summary.profiles.push(result);
 const fail=(label)=>summary.failures.push({width,touch,forced,label});
 async function activate(el,space=false){
  if(touch)await el.tap();
  else {
   await el.focus();
   await p.keyboard.press(space?'Space':'Enter');
  }
 }
 async function group(id){
  const buttons=p.locator('#'+id+' button');
  const count=await buttons.count();
  if(count<2)fail('group count '+id);
  const rows=[];
  for(let i=0;i<count;i++){
   const b=buttons.nth(i);
   if(!touch&&i>0){
    await p.keyboard.press('Tab');
    if(!await b.evaluate(el=>document.activeElement===el))fail('tab order '+id+'/'+i);
    await p.keyboard.press(i%2?'Space':'Enter');
   }else await activate(b);
   const row=await b.evaluate((el,id)=>{
    const box=el.parentElement,group=box.getAttribute('aria-label');
    return {name:el.getAttribute('aria-label')||el.innerText,group,pressed:el.getAttribute('aria-pressed')==='true',
     active:el===document.activeElement&&el.matches(':focus-visible'),selected:box.querySelectorAll('[aria-pressed=true]').length,
     status:id==='reserveMode'?document.querySelector('#ratioText').innerText:document.querySelector('#announce').innerText};
   },id);
   if(!row.name||!row.group||row.selected!==1||!row.pressed||(!touch&&!row.active))fail('active state '+id+'/'+i);
   rows.push(row);
  }
  result.activations.push({id,rows});
 }
 async function sampleRange(mode){
  const price=p.locator('#price'),samples=[];
  await price.scrollIntoViewIfNeeded();
  if(!touch)await price.focus();
  const r=await price.boundingBox();
  const full=width===320&&!touch;
  const specs=touch?[.01,.5,.99]:full?Array.from({length:76},(_,i)=>i):[0,1,75,74];
  for(const v of specs){
   if(touch)await price.tap({position:{x:Math.round(r.width*v),y:r.height/2}});
   else await p.keyboard.press(v===0?'Home':v===75&&!full?'End':v===74&&!full?'ArrowLeft':'ArrowRight');
   const d=await price.evaluate(el=>{
    const labels=[...document.querySelectorAll('#revGrid .cell')];
    return {value:+el.value,aria:el.getAttribute('aria-valuetext'),shown:document.querySelector('#readout').value,
      cells:labels.length,meets:labels.filter(x=>x.innerText.includes('Meets')).length,
      stated:parseInt(document.querySelector('#ratioText').innerText,10)};
   });
   const amount=(d.value/100).toFixed(2)+'%';
   if(d.cells!==6||d.stated!==d.meets||d.shown!==amount||d.aria!==amount+' per conversion'||(!touch&&v!==d.value))fail('slider '+mode+'/'+v);
   samples.push(d);
  }
  if(touch&&(samples[0].value!==0||samples[2].value!==75||samples[1].value<35||samples[1].value>40))fail('touch endpoints '+mode);
  result.ranges.push({mode,samples});
 }
 if(!touch){
   await p.keyboard.press('Tab');await p.keyboard.press('Enter');
   result.skip=await p.evaluate(()=>document.activeElement.id);
   await p.keyboard.press('Tab');
   result.afterSkip=await p.evaluate(()=>document.activeElement.parentElement.id);
   if(result.skip!=='content'||result.afterSkip!=='poolTime')fail('skip');
 }
 for(const id of ['poolTime','setup','cut','exitRule'])await group(id);
 await activate(p.locator('#costDetail summary'));
 const price=p.locator('#price');
 result.rangeShape=await price.evaluate(e=>[e.min,e.max,e.step,e.labels[0]?.innerText,e.getAttribute('aria-describedby')]);
 if(result.rangeShape.join('/')!=='0/75/1/Conversion cost each way/ratioText')fail('slider metadata');
 for(const mode of ['post_buy','unchanged']){
  await activate(p.locator('#reserveMode [data-v='+mode+']'));
  await sampleRange(mode);
 }
 await group('reserveMode');
 if(!touch&&!forced){
  const sample=await contrast(p,'#pools .label, #pools .tile, #pools .switch button,#pools h2,#pools h3,#timing,#lines,.key,#settlement,#converter p,#converter label,#readout,#revGrid');
  result.text.push({panel:'pools',...sample});
 }
 const anchor=p.locator('.choices a[href="#hold"]');await activate(anchor);
 await p.locator('#hold').waitFor({state:'visible'});
 if(await anchor.getAttribute('aria-current')!=='page'||!await p.locator('#pools').isHidden())fail('navigation');
 for(const id of ['years','longCost','remove','bars'])await group(id);
 await activate(p.locator('#hold summary').first(),true);
 if(!await p.locator('#hold details .explain').first().isVisible())fail('hold disclosure');
 if(!touch&&!forced){
  const sample=await contrast(p,'#hold .label,#hold button,#hold h2,#hold h3,#hold .caution,#basis,#longInsight,#longDetail,#hold details');
  result.text.push({panel:'hold',...sample});
 }
 await activate(p.locator('.choices a[href="#pools"]'));
 await p.locator('#pools').waitFor({state:'visible'});
 result.preserved=await p.evaluate(()=>[document.querySelector('#reserveMode [aria-pressed=true]').dataset.v,document.querySelector('#price').value,document.querySelector('#costDetail').open]);
 if(result.preserved[0]!=='unchanged'||!result.preserved[2])fail('preserve choices');
 if(events.errors||events.blocked)fail('unexpected activity');
 await ctx.close();
 console.log(width,touch,forced,result.text.map(r=>[r.panel,r.sampled,r.worst?.ratio,r.lowCount]),summary.failures.slice(0,6));
}
withBrowser(async browser=>{
 for(const spec of [[320],[390,true],[1440],[390,false,true]])await examine(browser,...spec);
 save(summary);
}).catch(e=>{console.error(e.stack.slice(0,500));process.exitCode=1});

