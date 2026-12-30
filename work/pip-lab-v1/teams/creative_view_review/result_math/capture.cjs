'use strict';
const fs=require('node:fs'), path=require('node:path'), {pathToFileURL}=require('node:url');
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const id=process.argv[2]||'825e61914e62';
if(!/^[0-9a-f]{12}$/.test(id))throw Error('invalid id');
const url=pathToFileURL(path.resolve(__dirname,'../../../creative_view/Panel-'+id+'.html')).href;
withBrowser(async browser=>{
  const ctx=await browser.newContext({offline:true,serviceWorkers:'block',locale:'en-US',timezoneId:'Asia/Jerusalem',
    viewport:{width:1280,height:900}});
  const p=await ctx.newPage(),errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  await ctx.route('**/*',route=>{
    if(route.request().url()===url)return route.continue();
    errors.push('Unexpected request');return route.abort();
  });
  await p.goto(url);
  await p.locator('html[data-ready=yes]').waitFor({timeout:10000});
  const staticInfo=await p.evaluate(()=>({
    ideas:[...document.querySelectorAll('.ideas article p')].map(e=>e.textContent),
    sources:[...document.querySelectorAll('.sources p')].map(e=>e.textContent),
    proof:document.querySelector('.proof p:last-of-type').textContent,
    initial:[...document.querySelectorAll('[aria-pressed=true]')].map(e=>Object.values(e.dataset)[0])
  }));
  const views=[];
  for(const window of ['later','early']){
    await p.locator('[data-window='+window+']').click();
    for(const cost of ['standard','stress']){
      await p.locator('[data-cost='+cost+']').click();
      for(const mode of ['Keep','Replace','Reset','Hold','BTC']){
        await p.locator('[data-mode='+mode+']').click();
        const v=await p.evaluate(()=>{
          const by=id=>document.getElementById(id), chart=by('chart');
          const row={selected:[...document.querySelectorAll('[aria-pressed=true]')].map(e=>Object.values(e.dataset)[0]),
            balances:[...document.querySelectorAll('#choose button')].map(b=>[b.dataset.mode,b.querySelector('span').textContent,b.getAttribute('aria-label')]),
            sizes:[...by('sizes').children].map(s=>[...s.children].map(c=>c.textContent)),dates:[]};
          for(const name of ['lead','balance','sales','change','win','gain','costs','net','declines','without','drawdown','priceHint',
              'insight','reason','what','method','evidence','sizing','stressReason','vote','mainKey','otherKey']){
            row[name]=by(name).textContent.trim();
          }
          const max=+chart.getAttribute('aria-valuemax');
          if(max<1||max>1500)throw Error('chart length');
          for(let i=0;i<=max;i++){
            chart.dispatchEvent(new KeyboardEvent('keydown',{key:i?'ArrowRight':'Home',bubbles:true,cancelable:true}));
            if(+chart.getAttribute('aria-valuenow')!==i)throw Error('index');
            const shown=[...by('chartData').children].map(e=>e.textContent).join('. ');
            if(shown!==chart.getAttribute('aria-valuetext'))throw Error('visible versus announced reading');
            row.dates.push(shown);
          }
          return row;
        });
        if(v.selected.join('/')!==[window,cost,mode].join('/'))throw Error('wrong controls');
        views.push(v);
      }
    }
  }
  await ctx.close();
  const data=JSON.stringify({id,staticInfo,errors,views})+'\n', file=path.join(__dirname,'Capture-'+id+'.json');
  if(!fs.existsSync(file))fs.writeFileSync(file,data,{flag:'wx'});
  if(fs.readFileSync(file,'utf8')!==data)throw Error('existing evidence differs');
  console.log(views.length,'views',views.reduce((s,v)=>s+v.dates.length,0),'readings',errors.length,'errors');
}).catch(e=>{console.error(e);process.exitCode=1});
