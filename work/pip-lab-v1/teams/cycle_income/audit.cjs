"use strict";
const fs=require("fs"),path=require("path"),assert=require("assert/strict"),crypto=require("crypto");
const {pathToFileURL}=require("url");
const {withBrowser}=require("../../../pip-next-lab/lab.cjs");
const root=__dirname;
function digest(data){return crypto.createHash('sha256').update(data).digest('hex')}
const test=process.argv[2];assert.match(test,/^(check|publish|first)$/);
const receipt=JSON.parse(fs.readFileSync(path.join(root,test==='first'?'Figures.json':'ApprovedFigures.json'),'utf8'));
function admit(file,bytes){
 if(typeof bytes==='string')bytes=Buffer.from(bytes,'utf8');
 const full=path.join(root,file);
 if(test==='publish'&&!fs.existsSync(full))fs.writeFileSync(full,bytes,{flag:'wx'});
 assert.deepEqual(fs.readFileSync(full),bytes);
 return digest(bytes)
}
async function qa(b){
 const ctx=await b.newContext({viewport:{width:1100,height:970},reducedMotion:'reduce',offline:true,serviceWorkers:'block'}),result={};
 try{
  for(const [src,sha] of Object.entries(receipt.outputs)){
    const name=src.replace('.svg','');
    assert(['Annual','Starts','Payments'].includes(name));
    const image=path.join(root,src);assert.equal(digest(fs.readFileSync(image)),sha);
    const p=await ctx.newPage();
    const requests=[],errors=[];
    p.on('request',r=>requests.push(r.url()));p.on('pageerror',e=>errors.push(e.message));
    const url=pathToFileURL(image).href;
    await p.goto(url);await p.evaluate(()=>document.fonts.ready);
    const metrics=await p.evaluate(()=>{
      const svg=document.querySelector('svg'),{width,height}=svg.viewBox.baseVal;
      const boxes=[...svg.querySelectorAll('text')].map(e=>{const a=e.getBBox();return [a.x,a.y,a.x+a.width,a.y+a.height,e.textContent]});
      const outside=boxes.filter(([x,y,r,d])=>x<0||y<0||r>width||d>height);
      const overlaps=[];
      for(const [i,a]of boxes.entries())for(const c of boxes.slice(i+1)){
         if(Math.min(a[2],c[2])-Math.max(a[0],c[0])>.3&&Math.min(a[3],c[3])-Math.max(a[1],c[1])>.3)overlaps.push([a[4],c[4]])
      }
      return {width,height,text:boxes.length,outside,overlaps,rows:svg.querySelectorAll('[data-i]').length,title:svg.querySelector('title').textContent}
    });
    assert.deepEqual(requests,[url]);assert.deepEqual(errors,[]);
    assert.deepEqual(metrics.outside,[]);assert.deepEqual(metrics.overlaps,[]);
    assert.equal(metrics.rows,name==="Payments"?166:144);
    const png=await p.screenshot({clip:{x:0,y:0,width:metrics.width,height:metrics.height},animations:'disabled'});
    result[src]={...metrics,hash:sha,png:admit(name+'.png',png)};
    await p.close();
  }
  console.log(admit("VisualCheck.json",JSON.stringify(result,null,2)+'\n'));
 }finally{await ctx.close()}
}
withBrowser(qa).catch(e=>{console.error(e.message);process.exitCode=1});
