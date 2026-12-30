const chart=el('chart');
function paint(){
 const r=chart.getBoundingClientRect(),w=Math.round(r.width),h=Math.round(r.height);
 if(!data||w<90||h<50)return;
 const y=data.ys,b=other.ys,n=y.length;
 const high=Math.max(cash,...y,...b),low=Math.min(cash,...y,...b),pad=Math.max(.08*(high-low),50000);
 const bot=h-29,top=11,left=w<460?44:49,right=w-7,span=right-left;
 const X=i=>left+i*span/(n-1);
 const Y=v=>bot-((v-low+pad)/(high-low+2*pad))*(bot-top);
 const grid=(v,col,extra='')=>'<path d="M'+left+' '+Y(v)+' H'+right+'" stroke="'+col+'" '+extra+'/>';
 let s='<defs><linearGradient id="fill" x2="0" y2="1"><stop stop-color="#6af4c4" stop-opacity=".18"/><stop offset="1" stop-color="#6af4c4" stop-opacity="0"/></linearGradient></defs>';
 for(let z=0;z<5;z++){
   const val=low-pad+(high-low+2*pad)*z/4;
   s+=grid(val,'#28323e')+'<text x="'+(left-7)+'" y="'+(Y(val)+3)+'" text-anchor="end">'+money(val,high>15000000?1:2)+'</text>';
 }
 const ticks=w<460?4:6;
 for(let m=0;m<ticks;m++){
   const pt=Math.round((n-1)*m/(ticks-1));
   s+='<text x="'+X(pt)+'" y="'+(bot+19)+'" text-anchor="'+(m===0?'start':m===ticks-1?'end':'middle')+'">'+stamp(at(pt),true)+'</text>';
 }
 const line=v=>v.map((value,i)=>(i===0?'M':'L')+X(i).toFixed(2)+' '+Y(value).toFixed(2)).join('');
 const main=line(y);
 s+='<path d="'+main+'L'+right+' '+bot+' L'+left+' '+bot+'Z" fill="url(#fill)"/>';
 s+=grid(cash,'#9daeba','stroke-dasharray="2 5"')+'<path d="'+line(b)+'" fill="none" stroke="#b8a4ff" stroke-width="1.6" opacity=".9" stroke-dasharray="5 3"/>';
 s+='<path d="'+main+'" fill="none" stroke="#6ff0c2" stroke-linejoin="round" stroke-width="1.85"/>';
 s+='<g id="cursor"><line y1="'+top+'" y2="'+bot+'" stroke="#8191a0" stroke-dasharray="3 4"/><circle id="comparison" r="3" fill="#c0b0fc"/><circle id="picked" r="4" fill="#6cf4c4" stroke="#10222a" stroke-width="1"/></g>';
 chart.innerHTML='<svg aria-hidden="true" viewBox="0 0 '+w+' '+h+'" width="'+w+'" height="'+h+'">'+s+'</svg>';
 scale={X,Y,left,span};
 chart.setAttribute('aria-valuemax',n-1);show(index);
}
function show(i){
 index=Math.min(data.ys.length-1,Math.max(0,i));
 const primary=data.ys[index],ref=other.ys[index],date=stamp(at(index))+' UTC';
 const label=titles[mode]+' '+money(primary,6),otherLabel=titles[otherKey]+' '+money(ref,6);
 el('cursor').setAttribute('transform','translate('+scale.X(index)+' 0)');
 el('picked').setAttribute('cy',scale.Y(primary));el('comparison').setAttribute('cy',scale.Y(ref));
 el('chartData').innerHTML='<b>'+date+'</b><span>'+label+'</span><span>'+otherLabel+'</span>';
 chart.setAttribute('aria-valuenow',index);
 chart.setAttribute('aria-valuetext',date+'. '+label+'. '+otherLabel);
}
function seek(e){
 if(!scale)return;
 const dx=e.clientX-chart.getBoundingClientRect().left-scale.left;
 show(Math.round(dx*(data.ys.length-1)/scale.span));
}
chart.onpointerdown=e=>{chart.focus({preventScroll:true});seek(e)};chart.onpointermove=seek;
chart.onkeydown=e=>{
 const steps={ArrowLeft:-1,ArrowDown:-1,ArrowRight:1,ArrowUp:1,PageUp:30,PageDown:-30,Home:-9999,End:9999};
 if(!Object.hasOwn(steps,e.key))return;
 e.preventDefault();show(index+steps[e.key]);
};
render();
let lastDimensions='';
new ResizeObserver(()=>{const k=chart.clientWidth+','+chart.clientHeight;if(k!==lastDimensions){lastDimensions=k;paint()}}).observe(chart);
document.fonts.ready.then(()=>{paint();document.documentElement.dataset.ready='yes'});
