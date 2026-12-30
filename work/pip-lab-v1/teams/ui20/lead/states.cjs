// Actual local report. Fetches, external links and service workers stay disabled.
const {withBrowser} = require('../../../../pip-next-lab/lab.cjs');
const {pathToFileURL,fileURLToPath} = require('node:url');
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const assert = require('node:assert/strict');
const lab = path.resolve(__dirname,'../../..');
const filename = process.argv[2]||'View-2dce4bc7731c.html';
assert.match(filename,/^View-[0-9a-f]{12}\.html$/);
const report = path.join(lab,'results_room',filename);
const hash = file => crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
const digest = hash(report);
assert.equal(digest.slice(0,12),filename.slice(5,-5));
const table = {
  vibe:{whole:12,2024:4,2025:4,2026:4},
  breezy:{full:83,explore:42,validation:19,later:22},
  jev:{early:[194,93],late:[202,91]},
  bees:{total:2,breezy:2,bizzy:2,boozy:2},
};
const checker = hash(__filename);
const evidence = {filename,digest,checker,screens:[],localSources:{},externalLinks:'Checked URL scheme and rel only. Never visited.'};
const uri = pathToFileURL(report).href;
const issues = [];

async function screen(browser,width) {
  const ctx=await browser.newContext({viewport:{width,height:885},locale:'en-US',
    serviceWorkers:'block',offline:true,colorScheme:'dark',timezoneId:'America/New_York',reducedMotion:'reduce'});
  try {
    await ctx.route('**/*',route=>{
      if(route.request().url()===uri && route.request().method()==='GET') return route.continue();
      issues.push([width,'unexpected resource']);
      return route.abort();
    });
    const page = await ctx.newPage();
    page.on('pageerror',()=>issues.push([width,'page error']));
    await page.goto(uri);
    await page.waitForSelector('html[data-ready=yes]',{timeout:5000});
    const samples = await page.evaluate(matrix=>{
      const $ = s=>document.querySelector(s);
      const $$ = s=>Array.from(document.querySelectorAll(s));
      const micro = text=>Math.round(Number(text.replace(/[,$+]/g,'').replace('−','-'))*1e6);
      const visible = s=>!!$(s).getClientRects().length;
      const results=[];
      for (const [key,windows] of Object.entries(matrix)){
        $('#cases [data-case='+key+']').click();
        for(const [period,expected] of Object.entries(windows)){
          $('#view').value=period;
          $('#view').dispatchEvent(new Event('change',{bubbles:true}));
          const bee=key==='bees';
          for(const fee of (bee?['reported']:['standard','stress'])){
            if(!bee) $('#fees [data-fee='+fee+']').click();
            const notes=[];
            const links=$$('#links a').map(a=>({name:a.innerText,url:a.href,safe:a.relList.contains('noopener')&&a.relList.contains('noreferrer')}));
            if($('#summary').dataset.study!==key || $('#summary').dataset.period!==period || $('#view').value!==period)
              notes.push('selection mismatch');
            if(visible('#fees')===bee || visible('#export')!==bee) notes.push('wrong costs visibility');
            if(!bee && !$('#fees [data-fee='+fee+'][aria-pressed=true]')) notes.push('wrong costs button');
            const rows=[];
            let pages=0;
            do {
              if(pages) $('#next').click();
              rows.push(...$$('#receipts tbody tr').map(r=>Array.from(r.cells,c=>c.innerText.trim())));
              pages++;
              if(pages>100) throw new Error('pagination did not end');
            }while(!$('#next').disabled);
            const n=Array.isArray(expected)?expected[+(fee==='stress')]:expected;
            if(rows.length!==n || new Set(rows.map(row=>row.slice(0,3).join('|'))).size!==n) notes.push('duplicate or missing ledger row');
            if(rows.some(row=>row.length!==6)) notes.push('columns');
            let net;
            if(!bee){
              if(rows.some(row=>micro(row[3])-micro(row[4])!==micro(row[5]))) notes.push('receipt equation');
              net=rows.reduce((n,row)=>n+micro(row[5]),0);
              if(!Number.isFinite(net) || Math.abs(8e6+net-micro($('#end').innerText))>(key==='jev'?50:5000)) notes.push('receipt sum');
              const startTooLate=rows.some((r,i)=>i>0&&Date.parse(r[2]+' UTC')>=Date.parse(rows[i-1][2]+' UTC'));
              if(startTooLate)notes.push('chronology');
            }
            const finalScreen=$('#pageText').innerText;
            if(pages>1){
              $('#back').click();
              if($('#next').disabled || $('#pageText').innerText===finalScreen) notes.push('back');
            }
            const overflow=document.documentElement.scrollWidth-innerWidth;
            const culprits=overflow?$$('body *').filter(e=>e.getBoundingClientRect().right>innerWidth+1)
              .map(e=>e.id||e.localName).slice(0,8):[];
            results.push({key,period,fee,end:$('#end').innerText,rows:rows.length,pages,net,overflow,culprits,links,notes});
          }
        }
      }
      return results;
    },table);
    assert.equal(samples.length,24);
    for(const sample of samples){
      const {key,period,fee,notes,overflow}=sample;
      const state=key+'/'+period+'/'+fee;
      if(overflow>0)notes.push('horizontal overflow '+overflow);
      for(const link of sample.links){
        if(!link.safe) notes.push('unsafe link attributes');
        if(link.url.startsWith('https:')){link.url=new URL(link.url).hostname;continue;}
        if(!link.url.startsWith('file:')){notes.push('unexpected link protocol');continue;}
        const source=fileURLToPath(link.url);
        const rel=path.relative(lab,source).replaceAll('\\','/');
        assert.ok(!rel.startsWith('..')&&!path.isAbsolute(rel));
        link.url=rel;
        if(!fs.existsSync(source))notes.push('broken source '+rel);
        else evidence.localSources[rel]=hash(source);
        if(key==='vibe' && period==='whole' && /independent/i.test(link.name) && rel.includes('vibe_cross'))
          notes.push('annual independent check shown for continuous case');
      }
      sample.links=sample.links.map(link=>link.url);
      if(notes.length)issues.push([width,state,...notes]);
    }
    const keyboard = [];
    for(const key of Object.keys(table)){
      await page.locator('#cases [data-case='+key+']').press('Enter');
      const chart=page.locator('#chart');
      const last=Number(await chart.getAttribute('aria-valuemax'));
      for(const [action,expected] of [['Home',0],['ArrowRight',1],['PageUp',11],['PageDown',1],['End',last],['ArrowLeft',last-1]]){
        await chart.press(action);
        assert.equal(Number(await chart.getAttribute('aria-valuenow')),expected);
        assert.match(await chart.getAttribute('aria-valuetext'),/UTC/);
        assert.ok(await page.locator('#tooltip').isVisible());
      }
      await chart.press('Escape');
      assert.equal(await page.locator('#tooltip').isVisible(),false);
      keyboard.push({study:key,points:last+1,keys:7});
    }
    const expectedOrder = samples.reduce((sum,s)=>sum+s.rows,0);
    console.log(width,samples.length,'states',expectedOrder,'rows',keyboard.length*7,'keys');
    evidence.screens.push({width,samples,keyboard,ledgerRows:expectedOrder});
  } finally { await ctx.close(); }
}

withBrowser(async browser=>{
  for(const width of [320,390,1366])await screen(browser,width);
  evidence.issues=issues;
  const dest=path.join(__dirname,'States-'+digest.slice(0,12)+'.json');
  const rendered=JSON.stringify(evidence,null,2)+'\n';
  if(fs.existsSync(dest))assert.ok(fs.readFileSync(dest,'utf8')===rendered,'Retain first receipt and use new version');
  else fs.writeFileSync(dest,rendered,{flag:'wx'});
  console.log(JSON.stringify(issues));
}).catch(e=>{console.error(e.message.slice(0,300));process.exitCode=1});
