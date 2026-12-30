'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {createHash}=require('node:crypto');
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const contrast=require('../../creative_view_review/accessibility/contrast.cjs');
const html=fs.readFileSync(process.argv[2],'utf8'),prefix=process.argv[3];
assert(/^[A-Za-z0-9_-]+$/.test(prefix));
const base={sha256:createHash('sha256').update(html).digest('hex'),createdUTC:new Date().toISOString(),panels:['pools','hold']};
async function open(browser,width,height=844,touch=false,forced=false){
 const ctx=await browser.newContext({viewport:{width,height},offline:true,isMobile:touch,hasTouch:touch,
 colorScheme:'dark',forcedColors:forced?'active':'none',reducedMotion:'reduce',serviceWorkers:'block',acceptDownloads:false,locale:'en-US'});
 const p=await ctx.newPage(),events={blocked:0,errors:0};
 const url='https://study.invalid/lab.html';let served=false;
 await ctx.route('**/*',r=>{
   if(!served&&r.request().url()===url&&r.request().isNavigationRequest()){
    served=true;return r.fulfill({contentType:'text/html; charset=utf-8',body:html});
   }
   events.blocked++;return r.abort();
 });
 await ctx.routeWebSocket('**/*',async r=>{events.blocked++;await r.close()});
 p.on('pageerror',()=>events.errors++);p.on('console',msg=>{if(msg.type()==='error')events.errors++});
 p.setDefaultTimeout(4000);await p.goto(url);await p.evaluate(()=>document.fonts.ready);
 return {ctx,p,events};
}
function save(data){fs.writeFileSync(path.join(__dirname,prefix+'.json'),JSON.stringify({...base,...data},null,2)+'\n',{flag:'wx'})}
async function shot(p,sel,suffix){await p.locator(sel).screenshot({path:path.join(__dirname,prefix+'-'+suffix+'.png'),animations:'disabled'})}
module.exports={open,save,shot,withBrowser,contrast,assert};

