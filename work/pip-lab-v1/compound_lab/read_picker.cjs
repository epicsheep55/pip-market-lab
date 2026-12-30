'use strict'
const {withBrowser}=require('../../pip-next-lab/lab.cjs');
const fs=require('fs'),path=require('path'),crypto=require('crypto'),{pathToFileURL}=require('url')
const href=path.join(__dirname,'../teams/moving_policy/Balance.html')
const sha=crypto.createHash('sha256').update(fs.readFileSync(href)).digest('hex');
const folder=path.join(__dirname,'Selection'+sha.slice(0,12));fs.mkdirSync(folder);
const uri=pathToFileURL(href).href;
withBrowser(async b=>{
 const issues=[],sizes=[];
 for(const width of [320,390,800,1366]){
  const p=await b.newPage({offline:true,viewport:{width,height:900},reducedMotion:'reduce',serviceWorkers:'block'});
  p.on('pageerror',e=>issues.push(e.name));
  p.on('request',r=>{if(r.url()!==uri&&!r.url().startsWith('data:'))issues.push('request')})
  await p.goto(uri)
  await p.evaluate(()=>document.fonts.ready)
  if(width!==await p.evaluate(()=>document.documentElement.scrollWidth))issues.push('width '+width);
  if(width===390)await p.screenshot({path:path.join(folder,'390-home.png')});
  sizes.push(width);await p.close();
 }
 fs.writeFileSync(path.join(folder,'QA.json'),JSON.stringify({sha,issues,sizes},null,2),{flag:'wx'});
 console.log(path.basename(folder),issues.length);
 if(issues.length)process.exitCode=1
}).catch(e=>{console.log(e.message.slice(0,96));process.exitCode=1})
