// Confirm where the fixed skip link actually appears on a direct mobile link.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {withBrowser}=require('../../../pip-next-lab/lab.cjs');
const id=process.argv[2];
if(!/^[0-9a-f]{12}$/.test(id))throw Error('Unexpected identifier');
const file=path.resolve(__dirname,'../../decision_lab/Lab-'+id+'.html');
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const url=require('node:url').pathToFileURL(file).href;
const out={sha256:sha(fs.readFileSync(file)),script:sha(fs.readFileSync(__filename)),views:[]};
if(!out.sha256.startsWith(id))throw Error('Digest mismatch');
withBrowser(async b=>{
 const c=await b.newContext({viewport:{width:390,height:844},hasTouch:true,offline:true,serviceWorkers:'block',locale:'en-US'});
 await c.route('**/*',x=>x.request().url().split('#')[0]===url?x.continue():x.abort());
 const p=await c.newPage();
 await p.goto(url+'#filters');await p.evaluate(()=>document.fonts.ready);
 for(const v of ['direct','top','idle','missing','canceled']){
  if(v==='idle')await p.locator('#filterRule').selectOption('12');
  if(v==='missing'){
   await p.locator('#filterGroup [data-v=solana]').tap();
   await p.locator('#filterRule').selectOption('11');
  }
  if(v==='canceled'){
   await p.locator('#filterTime [data-v=validation]').tap();
   await p.locator('#filterRule').selectOption('8');
  }
  if(v!=='direct')await p.evaluate(()=>scrollTo(0,0));
  const box=await p.locator('a.skip').boundingBox();
  const offset=await p.evaluate(()=>scrollY);
  if(box.y+box.height>0)throw Error('Unexpected skip link in view');
  const filename='Mobile-'+id+'-'+v+'.png',dest=path.join(__dirname,filename);
  const image=await p.screenshot({fullPage:v!=='direct',animations:'disabled'});
  if(!fs.existsSync(dest))fs.writeFileSync(dest,image,{flag:'wx'});
  out.views.push({v,box,offset,filename,sha256:sha(fs.readFileSync(dest))});
 }
 await c.close();
 const fileOut=path.join(__dirname,'Mobile-'+id+'.json');
 const data=JSON.stringify(out,null,2)+'\n';
 if(!fs.existsSync(fileOut))fs.writeFileSync(fileOut,data,{flag:'wx'});
 else if(fs.readFileSync(fileOut,'utf8')!==data)throw Error('Changed viewport evidence');
 console.log(out.views.map(x=>[x.v,x.offset,x.box.y+x.box.height]));
}).catch(e=>{console.error(e.message.slice(0,250));process.exitCode=1});
