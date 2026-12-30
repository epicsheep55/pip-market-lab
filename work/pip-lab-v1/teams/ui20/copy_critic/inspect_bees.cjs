'use strict';
const path = require('node:path');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const {pathToFileURL} = require('node:url');
const lab = path.resolve(__dirname, '../../..');
const {withBrowser} = require(path.resolve(lab, '../pip-next-lab/lab.cjs'));
const tag = process.argv[2] || '226b69d65b15';
assert.match(tag, /^[a-f0-9]{12}$/);
const file = path.join(lab,'results_room','View-'+tag+'.html');
const sha256 = createHash('sha256').update(fs.readFileSync(file)).digest('hex');
assert(sha256.startsWith(tag));
const url = pathToFileURL(file).href;
const report={sha256,viewport:'390x844',unexpected_requests:0,page_errors:0,series:{}};
withBrowser(async browser=>{
  const ctx = await browser.newContext({offline:true,serviceWorkers:'block',locale:'en-US',
        viewport:{width:390,height:844},colorScheme:'dark'});
  await ctx.route('**/*',r=>{
    if(r.request().url()===url)return r.continue();
    ++report.unexpected_requests;
    return r.abort();
  });
  const page = await ctx.newPage();
  page.setDefaultTimeout(5000);
  page.on('pageerror',()=>++report.page_errors);
  await page.goto(url);
  await page.waitForSelector('html[data-ready=yes]');
  await page.locator('#cases button[data-case=bees]').click();
  await page.locator('.exitNote summary').click();
  for (const subject of ['total','breezy','bizzy','boozy']){
    const row=page.locator('#beeRows button[data-peak='+subject+']');
    await row.press('Enter');
    assert.equal(await row.getAttribute('aria-pressed'),'true');
    assert.equal(await page.locator('#view').inputValue(),subject);
    const capture=await page.evaluate(()=>{
      const text=e=>e.textContent.trim().replace(/\s+/g,' ');
      return {headline:Object.fromEntries(['take','reason','peakIntro','peakNote','topHour','readout',
        'exitSubject','exitFinding'].map(id=>[id,text(document.getElementById(id))])),
        chartHigh:document.querySelector('#chart circle[data-high]').dataset.high,
        chartReadout:document.getElementById('chart').getAttribute('aria-valuetext'),
        rows:Object.fromEntries([...document.querySelectorAll('.beeLine')].map(r=>[r.dataset.peak,
          [...r.children].map(c=>[text(c.querySelector('strong')),text(c.querySelector('small'))]) ])),
        comparisons:{}};
    });
    for(const rule of ['fixed_1','fixed_2','fixed_5','trail_1']){
      await page.locator('#exitRules button[data-rule='+rule+']').click();
      assert.equal(await page.locator('#exitRules button[aria-pressed=true]').getAttribute('data-rule'),rule);
      capture.comparisons[rule]=await page.evaluate(()=>({
        instruction:document.getElementById('exitHow').textContent,
        verdict:document.getElementById('exitVerdict').textContent,
        result:[...document.querySelectorAll('#exitResult>div')].map(c=>[...c.children].map(x=>x.textContent)),
        comparison:document.getElementById('exitFinding').innerText
      }));
    }
    report.series[subject]=capture;
  }
  await page.locator('#cases button[data-case=jev]').click();
  assert(await page.locator('#peakBoard').isHidden());
  assert(await page.locator('#exitExperiment').isHidden());
  assert.equal(report.unexpected_requests+report.page_errors,0);
  const output=path.join(__dirname,'BeeViews-'+tag+'.json');
  const body=JSON.stringify(report,null,2)+'\n';
  if(fs.existsSync(output))assert.equal(fs.readFileSync(output,'utf8'),body);
  else fs.writeFileSync(output,body,{flag:'wx'});
  console.log('Four keyboard peak choices, 16 rule selections and return to Jev verified offline.');
  await ctx.close();
}).catch(e=>{console.error(e.message.slice(0,230));process.exitCode=1});
