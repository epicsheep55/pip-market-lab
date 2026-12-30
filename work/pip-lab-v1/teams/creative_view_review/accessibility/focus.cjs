'use strict';
const fs=require('node:fs'),path=require('node:path');
const {open,hash}=require('./matrix.cjs');
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const html=fs.readFileSync(process.argv[2],'utf8'),prefix=process.argv[3];
const result={sha256:hash(html),measurements:[]};
withBrowser(async browser=>{
 for(const profile of [{width:320,height:720},{width:390,height:844,forced:true},{width:768,height:820},{width:1440,height:900}]){
  const {ctx,p}=await open(browser,html,profile);
  await p.keyboard.press('Tab');await p.keyboard.press('Enter');await p.keyboard.press('Tab');
  const legend=p.locator('.keys');
  for(const trial of [false,true]){
   if(trial)await p.addStyleTag({content:'#chart { margin-top:8px }'});
   const rect=await legend.boundingBox(),chart=await p.locator('#chart').boundingBox();
   const clip={x:Math.ceil(rect.x),y:Math.floor(rect.y)-1,width:Math.floor(rect.width),height:Math.ceil(rect.height)+12};
   const blank=await p.screenshot({clip,style:'#chart:focus-visible { outline:none!important }.keys{visibility:hidden!important}'});
   const clean=await p.screenshot({clip,style:'#chart:focus-visible { outline:none!important }'});
   const actual=await p.screenshot({clip});
   const counts=await p.evaluate(async urls=>{
    const data=[];
    for(const raw of urls){
     const img=await createImageBitmap(new Blob([Uint8Array.from(atob(raw),c=>c.charCodeAt(0))],{type:'image/png'}));
     const c=document.createElement('canvas');c.width=img.width;c.height=img.height;
     const g=c.getContext('2d');g.drawImage(img,0,0);data.push(g.getImageData(0,0,img.width,img.height).data);
    }
    const [blank,clean,actual]=data;let overlap=0,solid=0;
    for(let i=0;i<blank.length;i+=4){
     const d=(a,b)=>Math.max(...[0,1,2].map(j=>Math.abs(a[i+j]-b[i+j])));
     if(d(blank,clean)>20&&d(clean,actual)>20){overlap++;if(d(blank,clean)>90)solid++}
    }
    return {overlap,solid};
   },[blank,clean,actual].map(b=>b.toString('base64')));
   const row={...profile,trial,clearance:chart.y-rect.y-rect.height,...counts};
   result.measurements.push(row);console.log(row);
   fs.writeFileSync(path.join(__dirname,prefix+'-'+profile.width+(trial?'-trial':'')+'.png'),actual,{flag:'wx'});
  }
  await ctx.close();
 }
 fs.writeFileSync(path.join(__dirname,prefix+'.json'),JSON.stringify(result,null,2)+'\n',{flag:'wx'});
});
