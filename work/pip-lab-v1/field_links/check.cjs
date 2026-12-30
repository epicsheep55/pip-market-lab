'use strict';
const {withBrowser}=require('../../pip-next-lab/lab.cjs');
const {pathToFileURL}=require('node:url');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const hash=f=>crypto.createHash('sha256').update(fs.readFileSync(f)).digest('hex');
const file=path.resolve(__dirname,'../../../outputs/Pip-Leap/Field/Field.html');
const url=pathToFileURL(file).href;
const fileHash=hash(file);
assert.equal(fileHash,'d54dd1bf104fa851522df2e50b13b098baa6fccf3232711593978413c11d551e');
const titles={quotes:'Could 62¢ cover both swaps?',wait:'Would checking back help?',timing:'Did the strongest move last?',four:'Did a longer hold help?'};
const widths=[320,390,1366],frags=Object.keys(titles);
withBrowser(async browser=>{
 let actions=0;
 for(const width of widths){
  const c=await browser.newContext({viewport:{width,height:852},offline:true,serviceWorkers:'block',timezoneId:'Asia/Jerusalem'});
  for(const [i,key] of frags.entries()){
   const p=await c.newPage(),errors=[],external=[];
   p.setDefaultTimeout(4800);
   p.on('pageerror',x=>errors.push(x.message));
   p.on('request',x=>{if(x.url().split('#')[0]!==url)external.push(x.resourceType())});
   async function expectTab(k){
    await p.waitForFunction(k=>document.querySelector('[aria-current="true"][data-tab]')?.dataset.tab===k,k);
    assert.equal(p.url(),url+'#'+k);
    assert.equal(await p.locator('[aria-current="true"][data-tab]').count(),1);
    assert.equal(await p.locator('#title').innerText(),titles[k]);
    assert.equal(await p.locator('#title').isVisible(),true);
    assert.equal(await p.locator('[data-tab="'+k+'"]').getAttribute('href'),'#'+k);
    assert.equal(await p.locator('[data-tab]').count(),4);
    assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
    actions++;
   }
   await p.goto(url+'#'+key);await expectTab(key);
   let next=frags[(i+1)%frags.length];
   const t=p.locator('[data-tab="'+next+'"]');
   await t.focus();await p.keyboard.press('Enter');await expectTab(next);
   await p.goBack();await expectTab(key);await p.goForward();await expectTab(next);
   await p.reload();await expectTab(next);
   await p.close();
  }
  console.log('navigation passed',width);
  await c.close();
 }
 assert.equal(hash(file),fileHash);assert.equal(actions,60);
 const dest=path.join(__dirname,'Checked.json'),data=JSON.stringify({fileHash,source:hash(__filename),widths,titles,actions},null,2)+'\n';
 if(!fs.existsSync(dest))fs.writeFileSync(dest,data,{flag:'wx'});
 assert.equal(fs.readFileSync(dest,'utf8'),data);
 console.log('verified',actions,hash(dest));
}).catch(e=>{console.error(e.stack.slice(0,800));process.exitCode=1});
