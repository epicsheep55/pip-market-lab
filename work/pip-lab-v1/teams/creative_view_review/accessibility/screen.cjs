'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const {open,paths,hash}=require('./matrix.cjs');
const html=fs.readFileSync(process.argv[2],'utf8'),prefix=process.argv[3];
assert(/^[a-zA-Z0-9_-]+$/.test(prefix));
const widths=[320,330,350,360,369,370,371,375,390,412,480,560,640,679,680,681,682,690,740,768,800,860,879,880,881,882,900,1024,1059,1060,1061,1280,1440];
const report={sha256:hash(html),widths:[],checks:0,issues:[]};
function check(paths){
 const q=s=>document.querySelector(s),all=s=>Array.from(document.querySelectorAll(s));
 const out={width:innerWidth,checks:0,overflow:0,issues:[],minimum:Infinity};
 const overlap=(a,b)=>Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>1&&Math.min(a.right,b.right)-Math.max(a.left,b.left)>1;
 for(const [w,c,m] of paths){
  for(const [k,v] of [['window',w],['cost',c],['mode',m]]){
   const el=q('[data-'+k+'="'+v+'"]');if(el.getAttribute('aria-pressed')!=='true')el.click();
  }
  const id=w+'/'+c+'/'+m;
  const issue=(name,detail)=>out.issues.push({id,name,detail});
  const overflow=document.documentElement.scrollWidth-document.documentElement.clientWidth;
  out.checks++;out.overflow=Math.max(out.overflow,overflow);
  if(overflow>1)issue('overflow',overflow);
  const labels=all('#chart text').map(el=>({value:el.textContent,r:el.getBoundingClientRect()}));
  const plot=q('.plot').getBoundingClientRect();
  for(const [i,label]of labels.entries()){
   if(label.r.left<plot.left-1||label.r.right>plot.right+1)issue('outside chart card',label.value);
   for(let j=0;j<i;j++)if(overlap(label.r,labels[j].r))issue('labels overlap',[label.value,labels[j].value]);
  }
  for(const el of all('button,dl>div,#sizes>div,.keys,#chartData,.topLine,.ideas article')){
   if(el.scrollWidth>el.clientWidth+1||el.scrollHeight>el.clientHeight+1)issue('clipped content',[el.tagName,el.innerText.slice(0,46),el.scrollWidth,el.clientWidth]);
   if(el.tagName==='BUTTON')out.minimum=Math.min(out.minimum,el.offsetHeight,el.offsetWidth);
  }
  const active=q('#choose [aria-pressed=true]'),style=getComputedStyle(active,'::after'),b=active.getBoundingClientRect();
  const dot={right:b.right-parseFloat(style.right)-1,top:b.top+parseFloat(style.top)+1};
  dot.left=dot.right-parseFloat(style.width);dot.bottom=dot.top+parseFloat(style.height);
  const range=new Range();range.selectNodeContents(active.querySelector('b'));
  for(const rect of range.getClientRects())if(overlap(dot,rect))issue('indicator covers title',m);
 }
 return out;
}
withBrowser(async browser=>{
 const {ctx,p,events}=await open(browser,html,{width:320,height:844});
 report.events=events;
 for(const width of widths){
  await p.setViewportSize({width,height:844});
  await p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  const row=await p.evaluate(check,paths);
  report.widths.push(row);report.checks+=row.checks;
  if(row.issues.length||row.minimum<24){
   report.issues.push(width);
   console.log(width,row.issues.length,row.issues.slice(0,1));
  }
  if([320,390,681,768,881,1440].includes(width)){
   await p.evaluate(()=>{for(const el of ['[data-window=later]','[data-cost=standard]','[data-mode=Keep]'])document.querySelector(el).click()});
   await p.screenshot({path:path.join(__dirname,prefix+'-'+width+'.png'),animations:'disabled',fullPage:width===320});
  }
 }
 await ctx.close();
 fs.writeFileSync(path.join(__dirname,prefix+'.json'),JSON.stringify(report,null,2)+'\n',{flag:'wx'});
 console.log(report.checks,report.issues,events);
});
