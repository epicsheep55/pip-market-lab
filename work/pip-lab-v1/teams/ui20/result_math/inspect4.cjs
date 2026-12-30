// Read the standalone dashboard in a fresh headless, offline context. No server or installed app.
'use strict';
const fs=require('node:fs'), path=require('node:path'), {pathToFileURL}=require('node:url');
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const id=process.argv[2]||'226b69d65b15';
if (!/^[a-f0-9]{12}$/.test(id)) throw Error('expected local preview id');
const file=path.resolve(__dirname,'../../../results_room/View-'+id+'.html');
const url=pathToFileURL(file).href;
withBrowser(async browser=>{
  const ctx=await browser.newContext({offline:true,viewport:{width:1350,height:900},locale:'en-US',
    timezoneId:'Asia/Jerusalem',serviceWorkers:'block'});
  const p=await ctx.newPage(), errors=[];
  p.on('pageerror',err=>errors.push(err.message));
  await ctx.route('**/*',route=>{
    if(route.request().url()===url) return route.continue();
    errors.push('unexpected request');return route.abort();
  });
  await p.goto(url);
  await p.locator('html[data-ready=yes]').waitFor({timeout:10000});
  const summaries=[];
  for(const study of ['vibe','breezy','jev','bees']){
    await p.locator('#cases button[data-case='+study+']').click();
    const periods=await p.locator('#view option').evaluateAll(options=>options.map(o=>o.value));
    for(const period of periods){
      await p.selectOption('#view',period);
      for(const fee of study==='bees'?['marks']:['standard','stress']){
        if(fee!=='marks')await p.locator('#fees button[data-fee='+fee+']').click();
        const view=await p.evaluate(()=>{
          const el=name=>document.getElementById(name);
          const result={study:el('summary').dataset.study,period:el('summary').dataset.period,
            fee:el('fees').hidden?'marks':el('fees').querySelector('[aria-pressed=true]').dataset.fee,
            selected:el('view').selectedOptions[0].textContent};
          for (const name of ['moneyLabel','end','return','count','legend','dates','readout','verdict','take',
              'reason','detail','auditIntro','decimalNote','method','boxes','announce']){
            result[name]=el(name).innerText.trim().replace(/\s+/g,' ');
          }
          result.facts=[...el('breakdown').children].map(x=>[...x.children].map(y=>y.textContent));
          result.links=[...el('links').children].map(x=>x.innerText);
          result.pages=[];result.receipts=[];
          do{
            result.pages.push(el('pageText').textContent);
            for(const r of el('receipts').querySelectorAll('tbody tr')){
              result.receipts.push([...r.children].map(cell=>cell.textContent));
            }
            if(el('next').disabled)break;
            if(result.pages.length>250)throw Error('paging did not end');
            el('next').click();
          }while(true);
          const chart=el('chart'),press=key=>chart.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}));
          result.paths=[...chart.querySelectorAll('.balance-path')].map(x=>+x.dataset.points);
          result.controls=[...chart.querySelectorAll('.control-path')].map(x=>+x.dataset.points);
          result.readings=[];
          const max=+chart.getAttribute('aria-valuemax');
          if(max<0||max>1200) throw Error('check point count');
          for(let i=0;i<=max;i++){
            press(i?'ArrowRight':'Home');
            if(+chart.getAttribute('aria-valuenow')!==i)throw Error('chart navigation lost position');
            result.readings.push(chart.getAttribute('aria-valuetext').trim());
          }
          press('Escape');
          result.panels=['peakBoard','exitExperiment'].map(n=>el(n).getBoundingClientRect().height>0);
          if(result.study==='bees'){
            for(const name of ['topHour','peakTitle','peakIntro','peakNote','exitSubject','exitFinding']){
              result[name]=el(name).textContent.trim();
            }
            result.board=[...el('beeRows').children].map(row=>({name:row.dataset.peak,
              pressed:row.getAttribute('aria-pressed'),
              cells:[...row.children].map(cell=>[cell.querySelector('strong').textContent,cell.querySelector('small').textContent])}));
            result.exits={};
            for(const btn of el('exitRules').children){
              btn.click();
              if(btn.getAttribute('aria-pressed')!=='true'||el('exitRules').querySelectorAll('[aria-pressed=true]').length!==1)throw Error('exit selection');
              result.exits[btn.dataset.rule]={label:btn.textContent,
                how:el('exitHow').textContent,verdict:el('exitVerdict').textContent,
                lines:[...el('exitResult').children].map(row=>[...row.children].map(c=>c.textContent))};
            }
            result.transitions=[];
            for(const to of ['bizzy','breezy','boozy','total',result.period]){
              el('beeRows').querySelector('[data-peak='+to+']').click();
              result.transitions.push([to,el('view').value,el('summary').dataset.period,el('topHour').textContent,
                el('exitSubject').textContent,el('exitRules').querySelector('[aria-pressed=true]').dataset.rule,
                [...el('exitResult').querySelectorAll('strong')].map(s=>s.textContent)]);
            }
          }
          return result;
        });
        if(view.study!==study||view.period!==period||view.fee!==fee)throw Error('selector mismatch');
        summaries.push(view);
      }
    }
  }
  await ctx.close();
  const data=JSON.stringify({id,errors,summaries})+'\n';
  const out=path.join(__dirname,'Rendered-'+id+'.json');
  if(!fs.existsSync(out))fs.writeFileSync(out,data,{flag:'wx'});
  if(fs.readFileSync(out,'utf8')!==data)throw Error('existing receipt changed');
  console.log(summaries.length,'views',summaries.reduce((n,x)=>n+x.readings.length,0),'readings',
      summaries.reduce((n,x)=>n+x.receipts.length,0),'receipt rows',errors.length,'page or network errors');
}).catch(e=>{console.error(e);process.exitCode=1});
