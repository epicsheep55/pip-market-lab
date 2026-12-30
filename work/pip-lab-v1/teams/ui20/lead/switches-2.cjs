// Visit each of the 12 directed case transitions once per width and revision.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const {pathToFileURL} = require('node:url');
const {withBrowser} = require('../../../../pip-next-lab/lab.cjs');
const root = path.resolve(__dirname, '../../../../..');
const sequence = [0,1,2,0,3,1,3,2,1,0,2,3,0];
assert.equal(new Set(sequence.slice(1).map((x,i)=>x+'-'+sequence[i])).size,12);
assert.ok(sequence.slice(1).every((x,i)=>x!==sequence[i]));
const hash = body => createHash('sha256').update(body).digest('hex');
const read = name => fs.readFileSync(path.resolve(__dirname,name));
const fixture = {
  scope:'#sample', chart:'svg', active:'[aria-pressed=true]',
  cases:['cross','breezy','jev','beebots'].map((name,i)=>({
    name, selector:'#'+name, expected:['Example '+name,'caption '+i], source:'#source-'+name
  }))
};

function uniqueWrite(name, value) {
  assert.match(name,/^[a-zA-Z0-9_-]+[.]json$/);
  const target = path.resolve(__dirname,name);
  const data = JSON.stringify(value,null,2)+'\n';
  if (fs.existsSync(target)) assert.equal(hash(read(name)),hash(data),'Retain the first run and use a new filename.');
  else fs.writeFileSync(target,data,{flag:'wx'});
}

async function probe(browser, config, width, inject=false) {
  const filename = config.preview ? path.resolve(root,config.preview) : path.resolve(__dirname,'switch-fixture-2.html');
  const preview = pathToFileURL(filename).href;
  const allowed = new Set([preview,...(config.assets||[]).map(item=>pathToFileURL(path.resolve(root,item)).href)]);
  const problems = [], visits = [], initial = new Map();
  const ctx = await browser.newContext({viewport:{width,height:860},serviceWorkers:'block',offline:true,
      locale:'en-US',colorScheme:'dark',reducedMotion:'reduce',timezoneId:'UTC'});
  try {
    await ctx.route('**/*', route => {
      if (route.request().method() === 'GET' && allowed.has(route.request().url())) return route.continue();
      problems.push('unexpected resource blocked');
      return route.abort();
    });
    const page = await ctx.newPage();
    page.on('pageerror',()=>problems.push('page error'));
    page.on('popup',async popup=>{problems.push('unexpected popup');await popup.close()});
    page.setDefaultTimeout(4000);
    await page.goto(preview,{waitUntil:'load'});
    if (inject && !config.preview) await page.evaluate(()=>window.testDefects=true);
    let prior = 'start';
    for(const i of sequence) {
      const item = config.cases[i], transition = prior+'-'+item.name;
      const picker = page.locator(item.selector);
      assert.equal(await picker.count(),1);
      await picker.click();
      await page.mouse.move(1,1);
      await page.evaluate(async()=>{
        await document.fonts.ready;
        await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
      });
      if (config.active && !(await picker.evaluate((el,selector)=>el.matches(selector),config.active)))
        problems.push(transition+' active');
      const result = page.locator(item.scope||config.scope);
      assert.equal(await result.count(),1);
      assert.ok(await result.isVisible());
      const chart = result.locator(item.chart||config.chart);
      assert.equal(await chart.count(),1);
      assert.ok(await chart.isVisible());
      const data = await result.evaluate(el=>({
        text: el.innerText.replace(/\s+/g,' ').trim(),
        links: Array.from(el.querySelectorAll('a[href]')).filter(a=>a.getClientRects().length)
          .map(a=>[a.innerText.trim(),a.getAttribute('href')])
      }));
      const shape = await chart.evaluate(el=>{
        const kinds = 'path,line,polyline,polygon,rect,circle,text,canvas';
        const all = [el,...el.querySelectorAll(kinds)];
        const attrs = ['aria-label','viewBox','d','points','x','x1','x2','y','y1','y2','cx','cy','width','height','transform'];
        return all.filter(a=>a.getClientRects().length).map(a=>[
          a.tagName,...attrs.map(k=>a.getAttribute(k)),a.tagName==='text'?a.textContent:null,
          a.tagName==='CANVAS'?a.toDataURL():null
        ]);
      });
      for(const [n,group] of (item.expected||[]).entries()) {
        if(![group].flat().some(word=>data.text.toLowerCase().includes(word.toLowerCase())))
          problems.push(transition+' missing text '+n);
      }
      if(item.source && !data.links.some(([,url])=>new RegExp(item.source,'i').test(url)))
        problems.push(transition+' source');
      const current = {text:hash(data.text),links:hash(JSON.stringify(data.links)),chart:hash(JSON.stringify(shape))};
      if(!initial.has(i)) initial.set(i,current);
      for(const part of Object.keys(current)) if(current[part]!==initial.get(i)[part])
        problems.push(transition+' changed '+part);
      visits.push(transition);
      prior = item.name;
    }
    if(new Set([...initial.values()].map(x=>x.chart)).size!==4) problems.push('indistinguishable charts');
    return {width,visits,problems,first:Object.fromEntries([...initial].map(([i,d])=>[config.cases[i].name,d]))};
  } finally { await ctx.close(); }
}

withBrowser(async browser=>{
  const configName = process.argv[2];
  const config = configName ? JSON.parse(read(configName)) : fixture;
  assert.equal(config.cases.length,4);
  const result = {scope:configName?'Report preview':'Synthetic fixture only',
    checker:hash(read('switches-2.cjs')), config:hash(JSON.stringify(config)),
    page:hash(configName ? fs.readFileSync(path.resolve(root,config.preview)) : read('switch-fixture-2.html')),
    runs:[]};
  for(const width of [360,1366]) {
    const sampled = await probe(browser,config,width);
    result.runs.push(sampled);
    if (!configName) {
      const faulty = await probe(browser,config,width,true);
      sampled.negativeControl = faulty.problems;
      for (const problem of ['cross-breezy missing text 1','breezy-jev active','jev-cross source','beebots-cross changed chart'])
        assert.ok(faulty.problems.includes(problem),problem);
    }
    console.log(width,JSON.stringify(sampled.problems),JSON.stringify(sampled.negativeControl||[]));
  }
  uniqueWrite(configName ? process.argv[3] : 'Fixture-2.json',result);
  assert.ok(result.runs.every(run=>run.problems.length===0),'Investigate the recorded mismatches.');
}).catch(e=>{ console.error(e.message.slice(0,320)); process.exitCode=1; });
