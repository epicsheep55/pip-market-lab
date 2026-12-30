'use strict';
const fs=require('node:fs'),path=require('node:path');
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const {createHash}=require('node:crypto');
const html=fs.readFileSync(process.argv[2],'utf8');
const prefix=process.argv[3];
if(!/^[a-zA-Z0-9_-]+$/.test(prefix)) throw Error('name');
async function read(browser,width,touch=false,forced=false){
 const ctx=await browser.newContext({viewport:{width,height:844},isMobile:touch,hasTouch:touch,offline:true,serviceWorkers:'block',forcedColors:forced?'active':'none',colorScheme:'dark',reducedMotion:'reduce'});
 const p=await ctx.newPage();
 await ctx.route('**/*',r=>r.request().url()==='https://study.invalid/'?r.fulfill({contentType:'text/html; charset=utf-8',body:html}):r.abort());
 await p.goto('https://study.invalid/');await p.evaluate(()=>document.fonts.ready);
 return {ctx,p}
}
const getOverflow=()=> {
 const w=document.documentElement.clientWidth;
 return {width:w,overflow:document.documentElement.scrollWidth-w,offscreen:Array.from(document.querySelectorAll('body *')).flatMap(el=>{
 const r=el.getBoundingClientRect();
 if(r.right<=w+1||r.width<=1)return [];
 return [{tag:el.localName,id:el.id,cls:el.getAttribute('class'),text:el.textContent.trim().slice(0,42),right:r.right}]
 })};
};
const focus=()=>Array.from(document.querySelectorAll('#cases button')).map(el=>{
 const s=getComputedStyle(el),sub=getComputedStyle(el.querySelector('small'));
 return {case:el.dataset.case,focused:document.activeElement===el,outline:s.outline,offset:s.outlineOffset,background:s.backgroundColor,sub:sub.color,ink:s.webkitTapHighlightColor};
});
const snap=async (p,label)=>p.screenshot({path:path.join(__dirname,prefix+'-'+label+'.png'),animations:'disabled'});
module.exports={read,prefix,html};
if(require.main===module)withBrowser(async browser=>{
 const result={sha256:createHash('sha256').update(html).digest('hex')};
 {
 const {ctx,p}=await read(browser,320);
 await p.locator('[data-case=bees]').click();result.bees=await p.evaluate(getOverflow);console.log(JSON.stringify(result.bees).slice(0,900));await snap(p,'320bees');await ctx.close();
 }
 {
 const {ctx,p}=await read(browser,390,true);
 await p.locator('[data-case=vibe]').tap();result.touch=await p.evaluate(focus);await snap(p,'tap');
 await p.evaluate(()=>new Promise(resolve=>{let n=21;function f(){if(n--<=0)resolve();else requestAnimationFrame(f)}f()}));await snap(p,'aftertap');
 await ctx.close();
 }
 {
 const {ctx,p}=await read(browser,390,false,true);
 result.before=await p.evaluate(focus);
 await p.keyboard.press('Tab');await p.keyboard.press('Tab');result.after=await p.evaluate(focus);await snap(p,'forced');
 await ctx.close();
 }
 console.log(result.touch[0],result.before[0],result.after[0]);
 fs.writeFileSync(path.join(__dirname,prefix+'.json'),JSON.stringify(result,null,2)+'\n',{flag:'wx'});
});
