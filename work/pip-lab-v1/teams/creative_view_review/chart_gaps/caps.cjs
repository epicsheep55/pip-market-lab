// Verify the rendered explanations separately from the full geometry test.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {pathToFileURL}=require('node:url'),{withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const name=process.argv[2]||'Panel-4a31bdb7de28.html';
if(!/^Panel-[a-f0-9]+\.html$/.test(name))throw Error('Expected versioned panel');
const file=path.join(__dirname,'../../../creative_view',name),url=pathToFileURL(file).href;
const {paths}=JSON.parse(fs.readFileSync(path.join(__dirname,'Rebuilt.json')));
const report={name,sha256:crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex'),rows:[],errors:[]};
withBrowser(async browser=>{
  const page=await browser.newPage({viewport:{width:320,height:800},offline:true,serviceWorkers:'block'});
  await page.route('**/*',r=>r.request().url()===url?r.continue():r.abort());
  await page.goto(url);await page.waitForSelector('html[data-ready=yes]',{timeout:5000});
  for(const [key,p] of Object.entries(paths)){
    const [period,cost,mode]=key.split('/');
    if(mode==='Cash')continue;
    const actual=await page.evaluate(([period,cost,mode])=>{
      const q=s=>document.querySelector(s);
      for(const [k,v] of Object.entries({window:period,cost,mode}))q('button[data-'+k+'="'+v+'"]').click();
      return Object.fromEntries(['reason','method','priceHint','declines','sizing','sizes'].map(k=>[k,q('#'+k).innerText]));
    },[period,cost,mode]);
    const active=['Keep','Replace','Reset'].includes(mode), stressed=cost==='stress',later=period==='later';
    const test=(ok,label)=>{if(!ok)report.errors.push(key+' '+label)};
    test(/10% of the settled account including fixed charges/.test(actual.method)===active,'scope');
    test(/\$1\.86.+exceeds the individual order limit/.test(actual.method)===(mode==='BTC'),'BTC comparison');
    test(actual.priceHint.includes(stressed?'0.50% + $0.0062':'0.20% + $0.0031'),'fee label');
    test(actual.declines===(p.requests_blocked?p.requests_blocked+' on '+p.blocked_mondays+' dates':'0'),'blocked tickets');
    test(actual.reason.includes('needed under the 10% rule')===(stressed&&later&&mode==='Keep'),'denial explanation scope');
    if(stressed&&later&&mode==='Keep'){
      const threshold=(620000+2*6200)*10;
      test(p.minimum_settled===threshold&&actual.reason.includes('$'+(threshold/1e6).toFixed(3))&&
           actual.reason.includes('$'+(p.final/1e6).toFixed(6))&&actual.reason.includes('7 Oct 2024'),'threshold');
      const draws=[...actual.sizes.matchAll(/([\d.]+)% drawdown/g)].map(x=>Number(x[1]));
      test(draws.length===3&&draws[2]>Math.max(draws[0],draws[1]),'flexible drawdown');
    }
    test(actual.sizing.includes('Six smaller buys')===(stressed&&later),'smaller ticket text');
    report.rows.push({key,...actual});
  }
  const dest=path.join(__dirname,name.replace('.html','-Caps.json'));
  if(!fs.existsSync(dest))fs.writeFileSync(dest,JSON.stringify(report,null,2)+'\n',{flag:'wx'});
  console.log(report.rows.length,'views',report.errors);
  if(report.errors.length)process.exitCode=1;
  await page.close();
}).catch(e=>{console.error(e);process.exitCode=1});
