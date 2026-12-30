// Read-only geometry of the income disclosure while both disclosures are open.
const income=$('income-evidence'), stock=$('stock-progress'), existing=$('verified-progress');
const visible=e=>!!e&&e.checkVisibility({checkVisibilityCSS:true, checkOpacity:true})&&e.getClientRects().length;
const box=e=>{const r=e.getBoundingClientRect();return [r.left,r.top,r.right,r.bottom]};
const overlap=([l,t,r,b],[x,y,w,h],margin=.5)=>Math.min(r,w)-Math.max(l,x)>margin&&Math.min(b,h)-Math.max(t,y)>margin;
const errors=[];
if(!income.open||!stock.open)errors.push('panels not both open');
if(existing.contains(income)||income.contains(existing))errors.push('panels nested');
if(overlap(box(existing),box(income)))errors.push('panels overlap');
const old=all('#verified-progress .pu-track');
if(old.length!==9||old.some(e=>!visible(e)))errors.push('original tracks missing or hidden');
const rows=all('#income-evidence .pu-track').map(e=>{
    const parent=e.parentElement, label=parent.querySelector('.pu-name,b,strong'),value=parent.querySelector('.pu-num,.pu-val span');
    const fill=e.firstElementChild;
    if(!visible(e)||!visible(label)||!visible(value)||!fill)errors.push('missing or hidden row content');
    if(!fill||!label||!value)return {};
    const frame=box(e), drawn=box(fill), style=getComputedStyle(fill);
    if(frame[2]-frame[0]<1||frame[3]-frame[1]<1||drawn[3]-drawn[1]<1||
       drawn[0]<frame[0]-.2||drawn[2]>frame[2]+.2||drawn[1]<frame[1]-.2||drawn[3]>frame[3]+.2||
       style.display==='none'||style.visibility!=='visible'||+style.opacity===0)errors.push('bad fill geometry');
    if(drawn[2]>drawn[0]&&style.backgroundImage==='none'&&
      (style.backgroundColor==='rgba(0, 0, 0, 0)'||style.backgroundColor===getComputedStyle(e).backgroundColor))errors.push('invisible fill');
    return {frame,drawn,text:label.innerText,fraction:value.innerText,role:e.getAttribute('role'),
        name:e.getAttribute('aria-label'),min:e.getAttribute('aria-valuemin'),now:e.getAttribute('aria-valuenow'),
        max:e.getAttribute('aria-valuemax'),speech:e.getAttribute('aria-valuetext'),value:parent.innerText};
});
const parentRect=box(income), parts=[];
const trackBoxes=all('#income-evidence .pu-track').map(box);
for(const [i,r] of trackBoxes.entries()){
    if(trackBoxes.slice(0,i).some(o=>overlap(o,r))||old.some(e=>overlap(box(e),r)))errors.push('track intersection');
}
for(const el of [income,...income.querySelectorAll('*')]){
    if(!visible(el))continue;
    if(el.clientWidth>0&&el.scrollWidth>el.clientWidth+1)errors.push('horizontal clipping on '+el.className);
    if(el.clientHeight>0&&el.scrollHeight>el.clientHeight+2&&['hidden','clip','scroll','auto'].includes(getComputedStyle(el).overflowY))errors.push('vertical clipping on '+el.className);
    for(const node of el.childNodes){
        if(node.nodeType!==3||!node.textContent.trim())continue;
        const range=document.createRange();range.selectNodeContents(node);
        for(const r of range.getClientRects()){
            if(r.width<1||r.height<1)continue;
            const rect=[r.left,r.top,r.right,r.bottom], text=node.textContent.trim().slice(0,36);
            if(rect[0]<parentRect[0]-1||rect[2]>parentRect[2]+1||rect[1]<parentRect[1]-1||rect[3]>parentRect[3]+1)
                errors.push('escaped text '+text);
            if(trackBoxes.some(t=>overlap(t,rect)))errors.push('text on track '+text);
            if(parts.some(other=>overlap(other,rect,2)))errors.push('text overlap '+text);
            parts.push(rect);
        }
    }
}
return {viewport:innerWidth,scroll:document.documentElement.scrollWidth,errors,rows,
         summary:income.querySelector('summary').innerText,copy:income.innerText,bounds:parentRect,stock:box(stock)};
