'use strict';
// Sample the rendered backdrop at 3 points per line, hiding glyphs only.
// A text shadow, blend mode, unusual fill, photograph or gradient needs manual review.
async function contrast(page, selector) {
  const lines = await page.evaluate(sel=>{
    const seen=new Set(), lines=[];
    for(const block of document.querySelectorAll(sel)){
      const walker=document.createTreeWalker(block,NodeFilter.SHOW_TEXT);
      for(let t=walker.nextNode();t;t=walker.nextNode()){
        if(!t.textContent.trim()||seen.has(t)) continue;
        seen.add(t);
        const el=t.parentElement;
        if(!el.checkVisibility({opacityProperty:true,visibilityProperty:true})) continue;
        const s=getComputedStyle(el);
        let opacity=1;
        for(let ancestor=el;ancestor;ancestor=ancestor.parentElement)
          opacity*=Number(getComputedStyle(ancestor).opacity);
        const range=new Range(); range.selectNodeContents(t);
        const cssColor=el instanceof SVGElement ? s.fill : s.webkitTextFillColor;
        const color=/^rgba?\(/.test(cssColor)?cssColor.match(/[\d.]+/g).map(Number):null;
        const size=parseFloat(s.fontSize), bold=Number(s.fontWeight)>=700;
        for(const r of range.getClientRects()){
          if(r.width<2 || r.height<2)continue;
          lines.push({
            x:r.left+scrollX,y:r.top+scrollY,w:r.width,h:r.height,opacity,color,
            tag:el.localName,ref:t.textContent.trim().slice(0,44),
            min:size>=24||(size>=56/3&&bold)?3:4.5
          });
        }
      }
    }
    return lines;
  },selector);
  const shot = await page.screenshot({fullPage:true,scale:'css',animations:'disabled',
    style:'*{-webkit-text-fill-color:transparent!important;text-shadow:none!important}svg text,svg tspan{opacity:0!important}'});
  return await page.evaluate(async ({lines,encoded})=>{
    const bytes=Uint8Array.from(atob(encoded),s=>s.charCodeAt(0));
    const img=await createImageBitmap(new Blob([bytes],{type:'image/png'}));
    const c=document.createElement('canvas'); c.width=img.width;c.height=img.height;
    const ctx=c.getContext('2d',{willReadFrequently:true});ctx.drawImage(img,0,0);
    const linear=v=>v<=0.04045?v/12.92:Math.pow((v+.055)/1.055,2.4);
    const luma=arr=>[.2126,.7152,.0722].reduce((sum,k,i)=>sum+k*linear(arr[i]/255),0);
    let minimum=Infinity, skipped=0, sampled=0, worst=null;
    const low=[];
    for (const line of lines){
      if(!line.color){skipped++;continue}
      const y=Math.floor(line.y+line.h*.5);
      const tests=[];
      for(const f of [.2,.5,.8]){
        const x=Math.floor(line.x+f*line.w);
        if(x<0||x>=img.width||y<0||y>=img.height)continue;
        const bg=Array.from(ctx.getImageData(x,y,1,1).data).slice(0,3);
        const a=(line.color[3]??1)*line.opacity;
        const fg=bg.map((v,i)=>line.color[i]*a+v*(1-a));
        const x1=luma(bg),x2=luma(fg);
        tests.push((Math.max(x1,x2)+.05)/(Math.min(x1,x2)+.05));
      }
      if(!tests.length){skipped++;continue}
      sampled++;
      const ratio=Math.min(...tests);
      const row={element:line.tag,sample:line.ref,ratio:+ratio.toFixed(3),minimum:line.min};
      if(ratio<minimum){minimum=ratio;worst=row}
      if(ratio<line.min)low.push(row);
    }
    img.close();
    return {sampled,skipped,worst,low:low.slice(0,6),lowCount:low.length};
  },{lines,encoded:shot.toString('base64')});
}


module.exports=contrast;
