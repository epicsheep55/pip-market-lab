(() => {
 const q = s => document.querySelector(s);
 const all = s => Array.from(document.querySelectorAll(s));
 const rect = e => e.getBoundingClientRect();
 const css = e => getComputedStyle(e);
 const choice = name => q('input[name="'+name+'"]:checked').value;
 const txt = e => e.innerText.replace(/\s+/g,' ').trim();
 const meta = () => ({
   width:innerWidth,page:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight,
   links:all('a').map(e=>e.getAttribute('href')),
   labels:all('.summary .line').map(e=>Array.from(e.children,txt)),
   bars:all('progress').map(e=>[e.value,e.max,e.getAttribute('aria-label')])
 });
 const measure = () => {
   const bad=[];
   for(const e of all('body *:not(i,script,style,svg,svg *,noscript,noscript *,.ruler,.ruler div)')){
     const r=rect(e),s=css(e);
     if(s.display==='none'&&e.matches('.brand span,.head p'))continue;
     if(e.matches('input')){
       if(r.height<44||r.width<44||!e.labels.length||e.disabled)bad.push(['radio',e.name,e.value,r.width,r.height]);
       continue;
     }
     const font=Math.max(parseFloat(s.fontSize),...Array.from(e.children,c=>parseFloat(css(c).fontSize)));
     if(!r.width||!r.height||r.left<-.55||r.right>innerWidth+.55||s.display==='none'||s.visibility!=='visible'||s.opacity==='0'
        ||(s.display!=='inline'&&e.clientWidth&&e.scrollWidth>e.clientWidth+1)
        ||(s.display!=='inline'&&e.clientHeight&&e.scrollHeight>e.clientHeight+1&&
           (s.overflowY!=='visible'||e.scrollHeight-e.clientHeight>Math.ceil(font*.24)))||parseFloat(s.fontSize)<13)
       bad.push([e.tagName,e.id||e.className,r.x,r.right,e.scrollWidth-e.clientWidth,e.scrollHeight-e.clientHeight]);
   }
   for(const selector of ['header>*','a','.hero>*','.summary .line>*','.main>*','.controls>*','.switch label','.amount>*',
     '#ledger>*','.proof article','footer span','.sizes>div','.pair>section','#flow tr','#cost tr','.totals>div',
     'ol li','.explain>div','.lower>section','.labels b']){
     const rs=all(selector).map(rect);
     for(let i=0;i<rs.length;i++)for(let j=0;j<i;j++){
       const a=rs[i],b=rs[j];
       if(Math.min(a.right,b.right)>Math.max(a.left,b.left)+.6&&Math.min(a.bottom,b.bottom)>Math.max(a.top,b.top)+.6)
         bad.push(['overlap',selector,i,j]);
     }
   }
   if(innerWidth!==document.documentElement.scrollWidth)bad.push('width mismatch');
   return bad;
 };
 const state = () => {
   const text=Object.fromEntries(['available','gap','what','cash','allow','fees','locked','need','verdict','note','feeNote']
      .map(k=>[k,txt(document.getElementById(k))]));
   const r=q('.ruler'), ruler=rect(r).width>0&&css(r).display!=='none';
   const shares=ruler?Array.from(r.children,e=>parseFloat(e.style.width)):null;
   const pixels=ruler?Array.from(r.children,e=>rect(e).width):null;
   const color=css(q('#verdict')).color;
   const live=q('#result').getAttribute('aria-live')==='polite' && q('#result').getAttribute('aria-atomic')==='true';
   return {method:choice('method'),fee:choice('fee'),held:choice('held'),text,ruler,shares,pixels,
     length:ruler?rect(r).width:0,color,live,issues:measure(),counters:meta().bars};
 };
 const sweep = () => {
   const rows=[];
   for(const m of all('input[name=method]')){
     m.click();
     for(const f of all('input[name=fee]')){
       f.click();
       for(const d of all('input[name=held]')){
         d.click();
         rows.push(state());
       }
     }
   }
   return rows;
 };
 const focus = () => {
   const e=document.activeElement, t=e.matches('input')?e.nextElementSibling:e, r=rect(t), s=css(t);
   return {id:e.getAttribute('href')||e.value||e.tagName,visible:e.matches(':focus-visible')&&s.outlineStyle==='solid'
      &&parseFloat(s.outlineWidth)>=2&&r.left>=0&&r.right<=innerWidth+.55&&r.bottom>0&&r.top<innerHeight};
 };
 const other = () => ({...meta(),issues:measure(),title:txt(q('h1'))});
 return {meta,measure,state,sweep,focus,other};
})()
