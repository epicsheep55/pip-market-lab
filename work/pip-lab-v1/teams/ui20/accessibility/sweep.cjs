'use strict';
const fs=require('node:fs'),path=require('node:path');
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const {createHash}=require('node:crypto');
const {read,prefix,html}=require('./inspect.cjs');
const widths=[320,330,340,341,342,350,360,369,370,375,390,412,560,561,600,740,741,768,950,951,1024,1120,1121,1280,1440];
const sweep=()=>{
 const rows=[], viewport=document.documentElement.clientWidth;
 const q=s=>document.querySelector(s), all=s=>Array.from(document.querySelectorAll(s));
 const select=q('#view');
 for(const button of all('#cases button')){
  button.click();
  for(const option of Array.from(select.options)){
   select.value=option.value;select.dispatchEvent(new Event('change'));
   for(const fee of (q('#fees').hidden?[null]:all('#fees button'))){
    if(fee)fee.click();
    const id=[button.dataset.case,option.value,fee?.dataset.fee||'marks'].join('/');
    const overflow=document.documentElement.scrollWidth-viewport;
    const labels=all('#chart text').map(el=>({rect:el.getBoundingClientRect(),label:el.textContent}));
    const overlap=[];
    for(let i=0;i<labels.length;i++)for(let j=0;j<i;j++){
      const a=labels[i].rect,b=labels[j].rect;
      if(Math.min(a.right,b.right)-Math.max(a.left,b.left)>1&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>1)overlap.push([labels[i].label,labels[j].label]);
    }
    const visible=all('#cases button,#view,#fees button,#back,#next,#links a').filter(el=>el.getClientRects().length);
    const hit=visible.filter(el=>{const r=el.getBoundingClientRect();return Math.min(r.width,r.height)<24}).length;
    const css=getComputedStyle(select),width=select.clientWidth-parseFloat(css.paddingLeft)-parseFloat(css.paddingRight);
    const canvas=document.createElement('canvas').getContext('2d');
    canvas.font=css.fontWeight+' '+css.fontSize+' '+css.fontFamily;
    const spare=Math.round(width-canvas.measureText(option.textContent).width);
    const incorrect=q('#summary').dataset.study!==button.dataset.case||q('#summary').dataset.period!==option.value
      ||!q('#announce').textContent.includes(option.textContent)||!q('#announce').textContent.includes(q('#end').textContent);
    rows.push({id,overflow,overlap,hit,spare,incorrect});
   }
  }
 }
 const compact=arr=>arr.length===rows.length?'all':arr.map(r=>r.id);
 return {viewport,states:rows.length,overflow:Math.max(...rows.map(r=>r.overflow)),
   affected:compact(rows.filter(r=>r.overflow>1)),overlap:rows.filter(r=>r.overlap.length).map(r=>[r.id,r.overlap]),
   under24:compact(rows.filter(r=>r.hit)),shortSelect:rows.filter(r=>r.spare<0).map(r=>[r.id,r.spare]),
   mismatched:compact(rows.filter(r=>r.incorrect))};
};
withBrowser(async browser=>{
 const {ctx,p}=await read(browser,320);
 const data={sha256:createHash('sha256').update(html).digest('hex'),widths:[],errors:0};
 if(process.argv[4]==='--trial'){
  data.temporaryCSS='@media (max-width:740px){#receipts thead{width:1px}} #fees button[aria-pressed=true]{box-shadow:inset 0 0 0 2px #6df5c5;text-decoration:underline;text-underline-offset:3px}';
  await p.addStyleTag({content:data.temporaryCSS});
  data.status=await p.locator('#fees button[aria-pressed=true]').evaluate(el=>getComputedStyle(el).boxShadow);
  data.header=await p.locator('#receipts thead').evaluate(el=>el.getBoundingClientRect().width);
 }
 p.on('pageerror',()=>data.errors++);
 for(const width of widths){
  await p.setViewportSize({width,height:844});const r=await p.evaluate(sweep);data.widths.push(r);
  if(r.overflow||r.overlap.length||r.under24.length||r.shortSelect.length||r.mismatched.length)
   console.log(width,r.overflow,r.affected.length,r.overlap.length,r.under24.length,r.shortSelect.length,r.mismatched.length);
 }
 data.checked=data.widths.reduce((sum,r)=>sum+r.states,0);
 fs.writeFileSync(path.join(__dirname,prefix+'.json'),JSON.stringify(data,null,2)+'\n',{flag:'wx'});
 console.log(data.checked,'checks',data.errors,'errors');
 await ctx.close();
});
