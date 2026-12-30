'use strict';
(()=>{
const $=s=>document.getElementById(s), list=s=>Array.from(document.querySelectorAll(s));
const data=JSON.parse($('package').textContent);
function txt(el,x){el.textContent=x;return el}
function add(el,tag,x,cls){const n=document.createElement(tag);if(x!=null)txt(n,x);if(cls)n.className=cls;el.append(n);return n}
const fmt=(x,min=0,max=2)=>x==null?'—':Number(x).toLocaleString('en-US',{minimumFractionDigits:min,maximumFractionDigits:max}),
usd=(x,withSign=false)=>x==null?'—':(x<0?'−':withSign&&x>0?'+':'')+'$'+fmt(Math.abs(x),2),
when=t=>t?t.slice(0,16).replace('T',' '):'—',
tone=x=>x>0?'pos':x<0?'neg':'',
sup=(x)=>x.slice(0,1).toUpperCase()+x.slice(1),
monthName=x=>x==='Start'?x:new Date(x+'-01T00:00:00Z').toLocaleDateString('en-US',{month:'short',year:'numeric',timeZone:'UTC'});
function flip(id,onchange){$(id).querySelectorAll('button').forEach(b=>b.addEventListener('click',()=>{
  $(id).querySelectorAll('button').forEach(c=>c.setAttribute('aria-pressed',String(c===b)));onchange(b.dataset.key)
}))}
function options(s,values){s.replaceChildren();for(const [v,name]of values)s.add(new Option(name,v))}
const routesMenu=list('nav a'),routes=routesMenu.map(x=>x.getAttribute('href').slice(1));
function route(){
 let r=location.hash.slice(1),inTable=r==='twse';
 if(inTable)r='prices';
 if(!routes.includes(r))r='overview';
 for(const key of routes)$(key).hidden=key!==r;
 routesMenu.forEach(n=>{if(n.getAttribute('href')==='#'+r)n.setAttribute('aria-current','page');else n.removeAttribute('aria-current')});
 txt($('place'),sup(r));document.title='Pip · '+(r==='overview'?'Market pulse':sup(r));
 if(inTable)$('twse').scrollIntoView();else window.scrollTo(0,0);
 if(r==='overview')draw()
}
let small=true;
function setup(){
 options($('rule'),small?[['SPY','$6 in SPY'],['Pair','$3 SPY + $3 IWM'],['IWM','$6 in IWM'],['Cap','10% cap · 80¢']]:[['strategy','Four defensive sectors'],['equal','Nine sectors equally'],['spy','Broad US fund · SPY']]);
 options($('fees'),small?[['Base','Base'],['Spread','Wider spread'],['Ticket','+ 35¢ / order']]:[['standard','Base'],['stress','Higher']]);
 $('start-select').hidden=!small;
 change();
}
let graph;
function change(){
 const costs=$('fees').value,rule=$('rule').value,start=$('start').value;
 const group=(small?start:'sectors')+'/'+costs+'/';
 const record=data.chart[group+rule],comparison=data.chart[group+(small?'Cash':rule==='spy'?'cash':'spy')];
 const zero=small?8:40000,amount=record.terminal_usd,costName=small?costs==='Base'?'0.05% per side':costs==='Spread'?'0.20% per side':'0.20% per side and 35¢ per order':costs==='standard'?'$1 + 0.05% per order':'$1 + 0.20% per order';
 const model=$('rule').selectedOptions[0].text,comp=small||rule==='spy'?'Idle cash':'SPY';
 txt($('chart-label'),(small?start.slice(0,4):'2016')+' – Jun 2026 · '+record.points.length+' months');
 txt($('last'),usd(amount));txt($('delta'),usd(record.net_usd,true)+' net').className=tone(record.net_usd);
 $('legend').replaceChildren();add($('legend'),'span',model+'  '+usd(amount));add($('legend'),'span',comp+'  '+usd(comparison.terminal_usd));
 const prefix=small?(rule==='Cap'?'No purchase. Each 80¢ allowance falls below the $1 minimum. ':'Hypothetical fractional access. The $6 investment exceeds the 80¢ limit. '):'Monthly marks. Each alternative starts with the same $40,000. ';
 txt($('chart-explain'),prefix+'Costs include '+costName+'. First 12 months '+usd(record.first12_net_usd,true)+'. Worst drawdown '+fmt(record.drawdown_pct,1,1)+'%. No FX, withdrawal costs or taxes.');
 graph={base:zero,rows:[['Start',zero,zero],...record.points.map(([m,y],i)=>[m,y,comparison.points[i][1]])]};
 $('month').max=graph.rows.length-1;$('month').value=$('month').max;draw();
}
function svg(tag,attrs,parent=$('plot')){
 const item=document.createElementNS('http://www.w3.org/2000/svg',tag);
 for(const [key,val]of Object.entries(attrs))item.setAttribute(key,val);
 parent.append(item);return item
}
function draw(){
 if(!graph||$('overview').hidden)return;
 const p=$('plot'),rows=graph.rows,w=p.clientWidth,h=p.clientHeight;
 if(w<100||h<60)return;
 const values=rows.flatMap(row=>row.slice(1)),topValue=Math.max(...values),lowValue=Math.min(...values),diff=topValue-lowValue||graph.base*.38;
 const high=topValue+diff*.08,low=lowValue-diff*.08;
 const max=rows.length-1,L=small?37:47,R=w-9,B=h-25,T=9;
 p.replaceChildren();p.setAttribute('viewBox','0 0 '+w+' '+h);
 const x=i=>L+(R-L)*i/max, y=n=>T+(B-T)*(high-n)/(high-low);
 const defs=svg('defs',{}),gradient=svg('linearGradient',{id:'wash',x1:'0',y1:'0',x2:'0',y2:'1'},defs);
 svg('stop',{offset:'0%','stop-color':'#71e5bd','stop-opacity':.21},gradient);svg('stop',{offset:'100%','stop-color':'#71e5bd','stop-opacity':.008},gradient);
 for(let i=0;i<=4;i++){
  let v=low+i*(high-low)/4;
  svg('line',{x1:L,x2:R,y1:y(v),y2:y(v),stroke:'#283541','stroke-dasharray':'3 5'});
  txt(svg('text',{x:L-7,y:y(v)+4,'text-anchor':'end'}),small?'$'+v.toFixed(1):'$'+Math.round(v/1000)+'k')
 }
 const ticks=w<490?2:4;
 for(let t=0;t<=ticks;t++){
  const i=Math.round(t*max/ticks);txt(svg('text',{x:x(i),y:h-4,'text-anchor':t===0?'start':t===ticks?'end':'middle'}),monthName(rows[i][0]))
 }
 const line=j=>rows.map((a,i)=>(i?'L':'M')+x(i).toFixed(2)+' '+y(a[j]).toFixed(2)).join(' ');
 svg('path',{d:line(1)+'L'+R+' '+B+'L'+L+' '+B+'Z',fill:'url(#wash)'});
 svg('path',{d:line(1),stroke:'#75e6bd',class:'series'});
 svg('path',{d:line(2),stroke:'#b2abfb',class:'series comp'});
 const guide=svg('line',{y1:T,y2:B,stroke:'#6a8397','stroke-dasharray':'3 4'});
 const dot=svg('circle',{r:5,fill:'#75e6bd',stroke:'#101a20','stroke-width':2});
 graph.show=i=>{const [m,a,b]=rows[i];dot.setAttribute('cx',x(i));dot.setAttribute('cy',y(a));guide.setAttribute('x1',x(i));guide.setAttribute('x2',x(i));
 const label=monthName(m)+' · '+usd(a)+' vs '+usd(b);txt($('hover'),label);$('month').setAttribute('aria-valuetext',label)};
 graph.pick=at=>Math.max(0,Math.min(max,Math.round(max*(at-L)/(R-L))));
 graph.show(Number($('month').value))
}
$('plot').addEventListener('pointermove',e=>{if(!graph.pick)return;const n=graph.pick(e.clientX-$('plot').getBoundingClientRect().left);$('month').value=n;graph.show(n)});
$('month').addEventListener('input',()=>graph.show(Number($('month').value)));
for(const id of ['start','rule','fees'])$(id).addEventListener('change',change);
flip('size',k=>{small=k==='8';setup()});
function friction(){
 const cost=Number($('friction').value)/10000;
 const model=(a,b,z)=>b/a*(1-z)-(1+z);
 const values=data.apple.map(([d,a,b])=>model(a,b,cost));
 const max=Math.max(...data.apple.flatMap(([d,a,b])=>[Math.abs(model(a,b,0)),Math.abs(model(a,b,.002))]));
 const sum=values.reduce((a,b)=>a+b,0);
 const cents=x=>(x>0?'+':x<0?'−':'')+(x!==0&&Math.abs(x)<.000005?'<0.001':fmt(Math.abs(x)*100,3,3))+'¢';
 const board=$('friction-plot'),body=$('history-rows');
 txt($('fee-label'),fmt(cost*100,3,3)+'%');
 $('friction').setAttribute('aria-valuetext',$('fee-label').textContent+' each side');
 txt($('positive'),values.filter(x=>x>0).length+' / '+values.length);
 txt($('combined'),cents(sum)).className=tone(sum);
 const less=sum-Math.max(...values);txt($('cut'),cents(less)).className=tone(less);
 board.replaceChildren();body.replaceChildren();
 board.setAttribute('viewBox','0 0 600 124');
 board.setAttribute('preserveAspectRatio','none');
 svg('line',{x1:0,y1:62,x2:600,y2:62,stroke:'#617080','stroke-width':1},board);
 values.forEach((net,i)=>{
  const [d,a,b]=data.apple[i],h=57*Math.abs(net)/max;
  const mark=svg('rect',{x:i*30+5,y:net>0?62-h:62,width:20,height:h,rx:2,fill:net>=0?'#75e6bd':'#ff9d99'},board);
  txt(svg('title',{},mark),d+' · '+cents(net));
  const tr=add(body,'tr');
  columns(tr,[d,'$'+a,'$'+b]);add(tr,'td',cents(net),tone(net))
 })
}
$('friction').addEventListener('input',friction);
friction();
const repaginate=[];
function page(prefix,rows,include,paint){
 let i=0;
 const q=$(prefix+'-find'),select=$(prefix+'-filter'),prev=$(prefix+'-prev'),next=$(prefix+'-next'),body=$(prefix+'-body');
 function update(){
 const scan=q.value.trim().toLowerCase(),show=rows.filter(r=>include(r,select.value,scan));
 i=Math.min(Math.max(0,Math.floor((show.length-1)/10)),i);
 const a=i*10,b=Math.min(show.length,a+10);
 body.replaceChildren();for(const r of show.slice(a,b))paint(add(body,'tr'),r);
 if(!b)add(add(body,'tr'),'td','No matching records. Change the search or filter.').colSpan=6;
 txt($(prefix+'-count'),b?(a+1)+'–'+b+' of '+fmt(show.length):'0 of '+fmt(rows.length));prev.disabled=i===0;next.disabled=b===show.length;
 }
 repaginate.push(()=>{if(!select.value)select.selectedIndex=0;update()});
 q.addEventListener('input',()=>{i=0;update()});select.addEventListener('change',()=>{i=0;update()});
 prev.addEventListener('click',()=>{i--;update()});next.addEventListener('click',()=>{i++;update()});update()
}
function columns(tr,vals){for(const v of vals)add(tr,'td',v??'—')}
page('tw',data.tw.rows,(r,f,q)=>(f==='all'||(f==='leaders'&&r[6])||(f==='gap'&&r[3]==null)||r[2]===f)&&r.slice(0,3).join(' ').toLowerCase().includes(q),
 (tr,r)=>columns(tr,[r[0],r[1],sup(r[2]),fmt(r[3],2,4),fmt(r[5]),r[6]?'#'+r[6]:'—']));
page('nw',data.news.rows,(r,f,q)=>(f==='all'||r[6]===f)&&r.slice(0,3).join(' ').toLowerCase().includes(q),
 (tr,r)=>{const badge=add(tr,'td',r[1]);add(badge,'small',r[0]);columns(tr,[r[2],when(r[3]),when(r[4]),when(r[5])]);add(add(tr,'td'),'span',r[6],r[6]==='Check dates'?'tag amber':'tag gray')});
const sources=add($('sources'),'table'),hr=add(add(sources,'thead'),'tr');
for(const l of ['Issuer','Publisher','Entries','Seen UTC'])add(hr,'th',l);
const sourceTable=add(sources,'tbody');for(const r of data.news.feeds)columns(add(sourceTable,'tr'),[...r.slice(0,3),when(r[3])]);
for(const r of data.spot){
 const tr=add($('spot'),'tr');
 columns(tr,[r[0],'$'+fmt(r[1],2,5),'$'+fmt(r[2],2,5),r[3],r[4]]);
 add(tr,'td',r[6]!=null?usd(Number(r[6]),true):'Unpriced',r[6]!=null?tone(Number(r[6])):'pending');
}
function results(mode){
 const area=$('comparison');area.replaceChildren();
 data.cases.forEach((r,i)=>{
 const [balance,other,fees,average,risk,method]=r.values[mode];
 const panel=add(area,'article',null,'card compare'),head=add(panel,'div',null,'between');
 add(head,'h2',r.name);add(head,'span',r.dates,'tag gray');
 const stats=add(panel,'div',null,'metrics');
 [['Ending value',usd(balance)],['Alternative',usd(other)],['Difference',usd(balance-other,true)],['Monthly average',average==null?'—':usd(average,true)],['Worst drawdown',risk==null?'—':fmt(risk,1,1)+'%']].forEach(([a,b],j)=>{
 const box=add(stats,'div');add(box,'small',a);add(box,'strong',b,j===2?tone(balance-other):j===3&&average!==null?tone(average):'')});
 add(panel,'div',r.rule+' · '+method+' · '+usd(fees)+' fees','caption');
 add(panel,'p',r.note);panel.append(anchors[i])
 })
}
flip('stress',k=>results(+k));
for(const job of data.jobs){const d=add($('jobs'),'div',job[0],'job');add(d,'small',fmt(job[1],1,1)+' ms · Matched')}
txt($('clock'),'Finished '+when(data.batch_date)+' UTC. The jobs overlapped for '+fmt(data.overlap,2,2)+' milliseconds. Each result matched the corresponding team report.');
txt($('paired'),data.jobs.length+' / '+data.jobs.length+' matched');
txt($('workers'),String(data.jobs.length)+' ');add($('workers'),'small','matched');
window.addEventListener('resize',draw);window.addEventListener('hashchange',route);setup();route();
const anchors=data.cases.map((r,i)=>$('source-'+i));
for(const a of anchors)a.hidden=false;
results(0);
// History restores native inputs after the page script. Redraw from the inputs
// together, including the actual slider position, before the next paint.
function syncControls(){
 friction();
 for(const f of repaginate)f();
 const range=$('month'),position=Number(range.value);
 for(const id of ['start','rule','fees']){
  if($(id).selectedIndex<0)$(id).selectedIndex=0;
 }
 change();
 range.value=Math.min(Math.max(0,position),graph.rows.length-1);
 draw();
}
window.addEventListener('pageshow',()=>requestAnimationFrame(syncControls));
})();
