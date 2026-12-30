'use strict';
// Exercise only the pools section in an offline tab. Read no other panels.
const path=require('node:path'),fs=require('node:fs'),{pathToFileURL}=require('node:url');
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const id=process.argv[2]||'893d5b5a5415';
if(!/^[a-f0-9]{12}$/.test(id))throw Error('invalid id');
const url=pathToFileURL(path.resolve(__dirname,'../../../decision_lab/Lab-'+id+'.html')).href;
withBrowser(async browser=>{
 const ctx=await browser.newContext({offline:true,serviceWorkers:'block',viewport:{width:1460,height:960},timezoneId:'Asia/Jerusalem'});
 const errors=[],p=await ctx.newPage();
 p.on('pageerror',e=>errors.push(e.message));
 await ctx.route('**/*',r=>{
   if(r.request().url()===url)return r.continue();
   errors.push('unexpected request');return r.abort();
 });
 await p.goto(url);
 await p.locator('#pools #gates article').first().waitFor({timeout:8000});
 const result=await p.locator('#pools').evaluate(panel=>{
   const q=sel=>panel.querySelector(sel),a=sel=>[...panel.querySelectorAll(sel)],id=s=>q('#'+s);
   const press=(field,value)=>{
      const b=q('#'+field+' button[data-v="'+value+'"]');
      b.click();
      if(b.getAttribute('aria-pressed')!=='true'||a('#'+field+' button[aria-pressed=true]').length!==1)throw Error('selector');
   };
   const controls=['poolTime','setup','cut','exitRule'];
   const keys=()=>controls.map(k=>q('#'+k+' button[aria-pressed=true]').dataset.v);
   const boot=keys(),views=[],rates=[];
   const choices=Object.fromEntries(controls.map(k=>[k,a('#'+k+' button').map(b=>[b.dataset.v,b.textContent])]));
   for(const [clock] of choices.poolTime)for(const [setup] of choices.setup)for(const [cost] of choices.cut)for(const [rule] of choices.exitRule){
     const state=[clock,setup,cost,rule];
     controls.forEach((k,i)=>press(k,state[i]));
     const cards=a('#gates article').map(x=>[...x.children].map(y=>y.textContent));
     const lanes=a('#lines .lane').map(x=>({left:[...x.children[0].children].map(y=>y.textContent),
       right:[...x.children[2].children].map(y=>y.textContent),end:x.querySelector('.run').style.width,
       markers:[...x.querySelectorAll('.marker')].map(m=>m.style.left)}));
     const slip=[...id('settlement').children].map(x=>x.tagName==='DL'?[...x.children].map(r=>[...r.children].map(y=>y.textContent)):x.textContent);
     views.push({state:keys(),cards,lanes,slip,timing:id('timing').innerText,title:id('saleTitle').textContent});
   }
   id('costDetail').open=true;
   const slider=id('price');
   for(const method of ['post_buy','unchanged']){
     press('reserveMode',method);
     for(let i=0;i<=75;i++){
       slider.value=String(i);slider.dispatchEvent(new Event('input',{bubbles:true}));
       const cells=a('#revGrid .cell').map(x=>[x.firstChild.textContent,...[...x.children].map(z=>z.textContent),x.classList.contains('pos')]);
       rates.push({method,i,label:id('readout').value,spoken:slider.getAttribute('aria-valuetext'),summary:id('ratioText').textContent,cells});
     }
   }
   return {boot,choices,views,rates,threshold:id('converter').lastElementChild.textContent,
      range:[slider.min,slider.max,slider.step],notes:a('details:not(#costDetail) p').map(e=>e.textContent)};
 });
 await ctx.close();
 const filename=path.join(__dirname,'Pools-'+id+'.json'),bytes=JSON.stringify({id,errors,...result})+'\n';
 if(!fs.existsSync(filename))fs.writeFileSync(filename,bytes,{flag:'wx'});
 if(fs.readFileSync(filename,'utf8')!==bytes)throw Error('receipt differs');
 console.log(result.views.length,'views',result.rates.length,'slider settings',errors.length,'errors');
}).catch(e=>{console.error(e);process.exitCode=1});
