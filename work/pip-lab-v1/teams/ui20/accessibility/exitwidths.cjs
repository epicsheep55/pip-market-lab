'use strict';
const fs=require('node:fs'),path=require('node:path');
const {createHash}=require('node:crypto');
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const {read,prefix,html}=require('./inspect.cjs');
const widths=[320,330,340,350,358,359,360,369,370,375,390,412,480,540,559,560,561,562,570,580,590,600,640,720,739,740,741,768,799,800,801,810,850,950,951,1024,1280,1440];
const report={sha256:createHash('sha256').update(html).digest('hex'),widths:[],cases:0,failures:[]};
const check=()=>{
 const q=s=>document.querySelector(s),all=s=>Array.from(document.querySelectorAll(s)),v=q('#view');
 const output={width:innerWidth,states:0,overflow:0,issues:[],minH:Infinity,minW:Infinity,missing:0};
 for(const option of Array.from(v.options)){
  v.value=option.value;v.dispatchEvent(new Event('change'));
  for(const rule of all('#exitRules button')){
   rule.click();const id=v.value+'/'+rule.dataset.rule;
   output.states++;
   const overflow=document.documentElement.scrollWidth-document.documentElement.clientWidth;
   output.overflow=Math.max(overflow,output.overflow);
   const r=rule.getBoundingClientRect();
   output.minH=Math.min(output.minH,r.height);output.minW=Math.min(output.minW,r.width);
   const right=q('#exitExperiment').getBoundingClientRect().right;
   if(q('#exitResult').innerText.includes('Unknown'))output.missing++;
   const targets=all('#exitRules button,#exitResult div,.beeLine,.exitNote,#peakNote');
   const bad=targets.filter(el=>el.scrollWidth>el.clientWidth+1||el.getBoundingClientRect().right>right+1).map(el=>el.className||el.innerText.slice(0,14));
   const overlap=all('#exitResult div').some(el=>{
    const amount=el.querySelector('strong').getBoundingClientRect(),labels=Array.from(el.querySelectorAll('small,span'));
    return labels.some(x=>{
     const rect=x.getBoundingClientRect();return Math.min(amount.right,rect.right)-Math.max(amount.left,rect.left)>1&&Math.min(amount.bottom,rect.bottom)-Math.max(amount.top,rect.top)>1;
    });
   });
   if(bad.length||overlap||overflow>1)output.issues.push({id,bad,overlap,overflow});
  }
 }
 return output;
};
withBrowser(async browser=>{
 const {ctx,p}=await read(browser,320);
 await p.locator('#cases [data-case=bees]').click();
 await p.locator('.exitNote summary').click();
 for(const width of widths){
  await p.setViewportSize({width,height:844});const out=await p.evaluate(check);
  report.widths.push(out);report.cases+=out.states;
  if(out.issues.length||out.states!==16||out.missing!==4||Math.min(out.minH,out.minW)<24)report.failures.push(width);
 }
 fs.writeFileSync(path.join(__dirname,prefix+'.json'),JSON.stringify(report,null,2)+'\n',{flag:'wx'});
 console.log(report.cases,report.failures,report.widths.find(x=>x.issues.length)?.issues[0]);await ctx.close();
});
