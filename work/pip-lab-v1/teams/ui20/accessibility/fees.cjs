'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const {createHash}=require('node:crypto');
const {read,prefix,html}=require('./inspect.cjs');
const report={sha256:createHash('sha256').update(html).digest('hex'),profiles:[]};
const lum=css=>css.match(/[\d.]+/g).slice(0,3).map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((sum,n,i)=>sum+[.2126,.7152,.0722][i]*n,0);
const ratio=(a,b)=>+((Math.max(lum(a),lum(b))+.05)/(Math.min(lum(a),lum(b))+.05)).toFixed(3);
withBrowser(async browser=>{
 for(const [width,phone,forced] of [[390,true,false],[320,false,false],[390,false,true]]){
  const {ctx,p}=await read(browser,width,phone,forced);
  const profile={width,phone,forced,states:[]};report.profiles.push(profile);
  for(const fee of ['standard','stress','standard']){
   const control=p.locator('[data-fee='+fee+']');
   if(phone)await control.tap();
   else {await control.focus();await p.keyboard.press('Enter')}
   const row=await p.evaluate(()=>{
    const active=document.querySelector('#fees [aria-pressed=true]'),s=getComputedStyle(active);
    return {selected:active.dataset.fee,shadow:s.boxShadow,outline:s.outline,offset:s.outlineOffset,
      background:s.backgroundColor,track:getComputedStyle(document.querySelector('#fees')).backgroundColor,
      name:document.querySelector('#announce').textContent};
   });
   assert.equal(row.selected,fee);assert(row.name.includes(fee+' costs'));
   if(forced){assert(/solid/.test(row.outline));}
   else {
    assert(row.shadow.includes('inset'));
    row.contrast=[ratio(row.shadow,row.background),ratio(row.shadow,row.track)];
    assert(Math.min(...row.contrast)>=3);
   }
   profile.states.push(row);
  }
  if(phone){
   await p.locator('[data-case=bees]').tap();profile.gaps=[];
   const chart=p.locator('#chart');const r=await chart.boundingBox();
   for(const gap of await p.locator('#chart [data-gap]').all()){
    const g=await gap.boundingBox();
    await chart.tap({position:{x:g.x-r.x+g.width*.5,y:g.y-r.y+g.height*.5}});
    const msg=await chart.getAttribute('aria-valuetext');
    const tooltip=await p.locator('#tooltip').innerText();
    profile.gaps.push({hours:await gap.getAttribute('data-gap'),msg,tooltip});
    assert(/unknown/.test(msg)&&/unknown/.test(tooltip));
   }
   assert.equal(profile.gaps.length,2);
   await chart.focus();await p.keyboard.press('End');
   profile.after=await chart.getAttribute('aria-valuetext');assert(/UTC/.test(profile.after));
  }
  await ctx.close();
 }
 fs.writeFileSync(path.join(__dirname,prefix+'.json'),JSON.stringify(report,null,2)+'\n',{flag:'wx'});
 console.log(report.profiles[0].states[0],report.profiles[0].gaps);
}).catch(e=>{console.error(e.stack);process.exitCode=1});

