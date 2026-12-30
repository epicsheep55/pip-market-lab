'use strict';
const path = require('node:path');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const {pathToFileURL, fileURLToPath} = require('node:url');
const lab = path.resolve(__dirname, '../../..');
const {withBrowser} = require(path.resolve(lab, '../pip-next-lab/lab.cjs'));
const tag = process.argv[2] || '2dce4bc7731c';
assert.match(tag, /^[a-f0-9]{12}$/);
const file = path.join(lab,'results_room','View-' + tag + '.html');
const sha256 = createHash('sha256').update(fs.readFileSync(file)).digest('hex');
assert(sha256.startsWith(tag));
const active = pathToFileURL(file).href;
const output = path.join(__dirname,'Observed-' + tag + '.json');
const run = {sha256, viewport:'390x844', blocked:0, studies:{}, states:[]};

withBrowser(async browser => {
  const ctx = await browser.newContext({offline:true, serviceWorkers:'block',
    viewport:{width:390, height:844}, locale:'en-US', colorScheme:'dark'});
  await ctx.route('**/*',route=>{
    if (route.request().url() === active) return route.continue();
    ++run.blocked;
    return route.abort();
  });
  const page = await ctx.newPage();
  page.setDefaultTimeout(5000);
  let errors = 0;
  page.on('pageerror',()=>++errors);
  await page.goto(active);
  await page.waitForSelector('html[data-ready=yes]');
  for(const study of ['vibe','breezy','jev','bees']){
    await page.locator('#cases button[data-case='+study+']').click();
    run.studies[study]=await page.evaluate(()=>({
      lessons: document.querySelector('#boxes').innerText,
      method: document.querySelector('#method').innerText
    }));
    for(const view of await page.locator('#view option').evaluateAll(choices=>choices.map(o=>o.value))){
      await page.locator('#view').selectOption(view);
      for(const fee of study==='bees' ? ['marks'] : ['standard','stress']){
        if(fee!=='marks') await page.locator('#fees button[data-fee='+fee+']').click();
        const state = await page.evaluate(()=>{
          const id=s=>document.getElementById(s);
          const text=s=>id(s).innerText.trim().replace(/\s+/g,' ');
          return {study:id('summary').dataset.study, view:id('summary').dataset.period,
            fee:id('fees').hidden?'marks':id('fees').querySelector('[aria-pressed=true]').dataset.fee,
            ...Object.fromEntries(['moneyLabel','end','return','dates','count','verdict','take',
              'reason','detail','readout','legend','decimalNote','announce'].map(k=>[k,text(k)])),
            lastMark:id('chart').getAttribute('aria-valuetext'),
            latestRow:id('receipts').querySelector('tbody tr').innerText.split('\n').join(' '),
            sources:[...id('links').querySelectorAll('a')].map(a=>[a.innerText.trim(),a.href])};
        });
        assert.deepEqual([state.study,state.view,state.fee],[study,view,fee]);
        for(const source of state.sources){
          if (source[1].startsWith('https:')) continue;
          const local=fileURLToPath(source[1]);
          source[1]=path.relative(lab,local).split(path.sep).join('/');
          assert(!source[1].startsWith('..'));
          if (!fs.existsSync(local)) source.push('Missing');
        }
        run.states.push(state);
      }
    }
  }
  assert.equal(run.states.length,24);
  assert.equal(errors,0);
  assert.equal(run.blocked,0);
  const report=JSON.stringify(run,null,2)+'\n';
  if(fs.existsSync(output)) assert.equal(fs.readFileSync(output,'utf8'),report);
  else fs.writeFileSync(output,report,{flag:'wx'});
  const local = run.states.flatMap(r=>r.sources).filter(r=>!r[1].startsWith('https:'));
  console.log('States',run.states.length,'local links',new Set(local.map(s=>s[1])).size,
    'missing',local.filter(s=>s[2]).length,'external requests',run.blocked,'page errors',errors);
  await ctx.close();
}).catch(e=>{console.error(e.message.slice(0,250));process.exitCode=1});
