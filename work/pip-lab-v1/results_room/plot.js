let chartMap,markerShow,lastWidth=0;
const chartEl=$('chart');
function plot(){
 const r=chartEl.getBoundingClientRect(),W=Math.floor(r.width),H=Math.floor(r.height);
 if(!points.length||W<75||H<80)return;
 const hist=key==='bees',step=key==='jev'||key==='breezy',cross=key==='vibe';
 const lowX=points[0][0], highX=points.at(-1)[0];
 const color=hist?'#90c0ff':current.last>=current.budget?'#69f4c4':'#ff998f';
 const left=hist?49:44,right=W-10,top=12,bottom=H-33,span=right-left;
 const all=[current.budget,...points.flatMap(p=>p.slice(1))];
 const high=Math.max(...all),low=Math.min(...all),margin=Math.max((high-low)*.085,current.budget*.01);
 const y1=low-margin,y2=high+margin;
 const X=t=>left+span*(t-lowX)/(highX-lowX),Y=v=>bottom-(v-y1)/(y2-y1)*(bottom-top);
 const f=n=>Number(n.toFixed(3)),color2='#baaffc';
 let html='<defs><linearGradient id="wash" x1="0%" y1="0%" x2="0%" y2="100%"><stop offset="0%" stop-color="'+color+'" stop-opacity=".18"/><stop offset="100%" stop-color="'+color+'" stop-opacity=".008"/></linearGradient><pattern id="missing" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(38)"><path d="M0 0V6" stroke="#f2c478" stroke-width="1.8" opacity=".36"/></pattern></defs>';
 const hline=(y,col,more='')=>'<line x1="'+left+'" x2="'+right+'" y1="'+y+'" y2="'+y+'" stroke="'+col+'" '+more+'/>';
 const count=W>560?6:4;
 for(let i=0;i<=4;i++){
   const v=y2-(y2-y1)*i/4,y=Y(v);
   html+=hline(y,'#26303a')+'<text text-anchor="end" x="'+(left-8)+'" y="'+(y+3)+'">'+money(v,hist?0:2)+'</text>';
 }
 for(let i=0;i<count;i++){
   const t=lowX+(highX-lowX)*i/(count-1),x=X(t);
   const stamp=date(t,highX-lowX>86400*200?'axis':'short');
   html+='<text x="'+x+'" y="'+(bottom+23)+'" text-anchor="'+(i===0?'start':i===count-1?'end':'middle')+'">'+stamp+'</text>';
 }
 html+=hline(Y(current.budget),'#8b9aa8','stroke-dasharray="3 6"');
 const groups=[[]];
 points.forEach((p,i)=>{
    if(hist&&i>0&&p[0]-points[i-1][0]>3600)groups.push([]);
    groups.at(-1).push(p);
 });
 if(hist)for(const gap of current.gaps){
   const start=X(gap[0]),w=X(gap[1])-start,mid=start+w/2;
   html+='<rect data-gap="'+((gap[1]-gap[0])/3600)+'" x="'+start+'" y="'+top+'" width="'+w+'" height="'+(bottom-top)+'" fill="url(#missing)"/>';
   if(w>37)html+='<rect x="'+(mid-16)+'" y="'+(top+4)+'" width="32" height="19" rx="4" fill="#30291f"/><text x="'+mid+'" y="'+(top+17)+'" text-anchor="middle" style="fill:#f6ce84">76h</text>';
 }
 function series(g,j,primary){
   let path='';
   g.forEach((p,i)=>{
     const x=f(X(p[0])),y=f(Y(p[j]));
     if(i===0)path='M'+x+' '+y;
     else path+=step?'H'+x+'V'+y:'L'+x+' '+y;
   });
   const y=f(Y(g.at(-1)[j])),x=f(X(g.at(-1)[0])),start=f(X(g[0][0]));
   if(primary)html+='<path d="'+path+'L'+x+' '+bottom+'H'+start+'Z" fill="url(#wash)"/>';
   html+='<path class="'+(primary?'balance-path':'control-path')+'" data-points="'+g.length+'" fill="none" stroke="'+(primary?color:color2)+'" stroke-linecap="round" stroke-linejoin="round" stroke-width="'+(primary?2.2:1.55)+'" '+(primary?'':'stroke-dasharray="5 4" opacity=".86"')+' d="'+path+'"/>';
   if(primary&&g.at(-1)===points.at(-1))html+='<circle cx="'+x+'" cy="'+y+'" r="7" fill="'+color+'" fill-opacity=".13"/><circle cx="'+x+'" cy="'+y+'" r="3.5" fill="'+color+'"/>';
 }
 if(cross)series(points,2,false);
 groups.forEach(g=>series(g,1,true));
 if(hist){
   const r=beeSummary.find(item=>item.id===choice);
   const mark=points[r.high],x=f(X(mark[0])),y=f(Y(mark[1]));
   html+='<circle data-high="'+mark[0]+'" cx="'+x+'" cy="'+y+'" r="8" fill="#77fcd4" fill-opacity=".19"/><circle cx="'+x+'" cy="'+y+'" r="4" fill="#77fcd4" stroke="#162022" stroke-width="1.2"/>';
 }
 if(cross){
   const map=new Map(points.map(p=>[p[0],p[1]]));
   for(const t of current.rows)if(map.has(t[2]))html+='<circle fill="'+(t[4]>=0?'#75eac1':'#ff9e97')+'" cx="'+X(t[2])+'" cy="'+Y(map.get(t[2]))+'" stroke="#10171e" stroke-width="1.4" r="3.6"/>';
 }
 chartEl.innerHTML='<svg width="'+W+'" height="'+H+'" aria-hidden="true" viewBox="0 0 '+W+' '+H+'">'+html+
   '<g id="tracker" style="display:none"><line x1="0" x2="0" y1="'+top+'" y2="'+bottom+'" stroke="#94a9b5" stroke-dasharray="2 3"/><circle id="located" r="5" fill="'+color+'" stroke="#16202a" stroke-width="2"/></g></svg>';
 chartEl.setAttribute('aria-valuemax',points.length-1);
 chartEl.setAttribute('aria-label',modes[key].name+' · '+(hist?'hourly observations':cross?'daily value after projected exit costs':'balance after each sale'));
 const tool=$('tooltip');
 chartMap=e=>{
    const px=e.clientX-chartEl.getBoundingClientRect().left,t=lowX+(px-left)/span*(highX-lowX);
    if(hist){
       const r=beeSummary.find(b=>b.id===choice);
       const [stamp,amt]=points[r.high],dy=e.clientY-chartEl.getBoundingClientRect().top-f(Y(amt));
       if(Math.hypot(px-f(X(stamp)),dy)<=4){probe=r.high;markerShow();return}
    }
    if(hist&&current.gaps.some(g=>t>g[0]+1800&&t<g[1]-1800)){
       chartEl.setAttribute('aria-valuetext','No hourly observation. The balance here is unknown.');$('tracker').style.display='none';tool.hidden=false;tool.innerHTML='<b>No hourly observation</b><span>The balance here is unknown.</span>';place(px);return;
    }
    let lo=0,hi=points.length-1;
    while(lo<hi){const m=(lo+hi)>>1;if(points[m][0]<t)lo=m+1;else hi=m}
    probe=lo>0&&Math.abs(points[lo-1][0]-t)<Math.abs(points[lo][0]-t)?lo-1:lo;
    markerShow();
 };
 function place(px){
   const tw=tool.offsetWidth;
   tool.style.left=Math.max(1,Math.min(W-tw-1,px+tw+21>W?px-tw-15:px+15))+'px';
 }
 markerShow=()=>{
   const p=points[probe],x=X(p[0]),y=Y(p[1]),title=date(p[0],cross?'date':'time')+' UTC';
   const who=hist?'Reported':cross?'Strategy':'Settled';
   const label=who+' '+money(p[1],hist?2:6);
   const alt=cross?'Hold BTC '+money(p[2],6):'';
   chartEl.setAttribute('aria-valuenow',probe);chartEl.setAttribute('aria-valuetext',title+'. '+label+'. '+alt);
   if(!hover)return;
   const loc=$('tracker');loc.style.display='block';loc.setAttribute('transform','translate('+x+' 0)');$('located').setAttribute('cy',y);
   tool.hidden=false;tool.innerHTML='<b>'+title+'</b><span>'+label+'</span>'+(alt?'<span>'+alt+'</span>':'');
   place(x);
 };
 markerShow();
}
function hide(){hover=false;$('tooltip').hidden=true;const g=$('tracker');if(g)g.style.display='none'}
chartEl.onpointermove=e=>{if(chartMap){hover=true;chartMap(e)}};
chartEl.onpointerdown=e=>{if(chartMap){chartEl.focus({preventScroll:true});hover=true;chartMap(e)}};
chartEl.onpointerleave=e=>{if(e.pointerType!=='touch')hide()};
chartEl.onfocus=()=>{hover=true;markerShow()};
chartEl.onblur=hide;
chartEl.onkeydown=e=>{
 const forward={ArrowRight:1,ArrowUp:1,PageUp:10},back={ArrowLeft:1,ArrowDown:1,PageDown:10};
 if(e.key==='Escape'){e.preventDefault();hide();return}
 if(e.key==='Home')probe=0;else if(e.key==='End')probe=points.length-1;
 else if(Object.hasOwn(forward,e.key))probe=Math.min(points.length-1,probe+forward[e.key]);
 else if(Object.hasOwn(back,e.key))probe=Math.max(0,probe-back[e.key]);else return;
 e.preventDefault();hover=true;markerShow();
};
document.addEventListener('pointerdown',e=>{if(!chartEl.contains(e.target))hide()});
new ResizeObserver(()=>{if(current){plot();if(lastWidth!==innerWidth){lastWidth=innerWidth;ledger()}}}).observe(chartEl);
const openCase=location.hash.slice(1);
switchStudy(Object.hasOwn(modes,openCase)?openCase:'vibe');
document.fonts.ready.then(()=>{plot();document.documentElement.setAttribute('data-ready','yes')});
