const $=id=>document.getElementById(id),all=q=>[...document.querySelectorAll(q)]
const txt=(k,v)=>$(k).textContent=v
const fmt=(q,p=0)=>Number(q).toLocaleString('en-US',{maximumFractionDigits:p,minimumFractionDigits:p})
const usd=(q,p=2,s=false)=>(q<-.000001?'−':q>.000001&&s?'+':'')+'$'+fmt(Math.abs(q),p)
const move=x=>usd(x,2,true)
const pct=(v,n=1)=>fmt(v,n)+'%'
const shortMonth=s=>['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][Number(s.slice(-2))-1]+' '+s.slice(0,4)
const pick=(id,pairs,current)=>{const e=$(id);e.replaceChildren(...pairs.map(([v,s])=>new Option(s,v)));e.value=String(current);if(e.selectedIndex<0)throw Error('Missing option')}
const addRow=(at,items)=>{const tr=document.createElement('tr');items.forEach((s,i)=>{const u=document.createElement(i?'td':'th');if(!i)u.scope='row';u.textContent=s;tr.append(u)});$(at).append(tr)}
const tint=(id,n)=>{for(const [name,on]of [['down',n<-.0001],['up',n>.0001]])$(id).classList.toggle(name,on)}
const avg=t=>(t.values.at(-1)-40000)/t.values.length
const diffs=x=>x.map((v,i)=>v-(x[i-1]??40000))
const facts=t=>{
 const delta=diffs(t.values),v=t.values
 return {last:v.at(-1),losses:delta.filter(x=>x<-.000001).length,hit:delta.filter(x=>x>=4000).length,
 mean:avg(t),min:Math.min(...delta),max:Math.max(...delta),
 years:v.filter((n,i)=>i>=11&&n-(v[i-12]??40000)>=48000).length}
}
let S,A,B,graph=null
const current=()=>Number($('month').value)
function changeStudy(){
 S=dataset.studies.find(s=>String(s.id)===$('study').value)
 if(!S)throw Error('Study unavailable')
 const items=S.series.map(t=>[t.key,t.label])
 pick('one',items,S.series[0].key);pick('two',items,S.series[1].key)
 const last=S.dates.length-1
 $('month').max=last;$('month').value=last
 pick('date',S.dates.map((d,i)=>[i,shortMonth(d)]),last)
 all('[data-test]').forEach(n=>n.hidden=Number(n.dataset.test)!==S.id)
 present()
}
function present(changed){
 const left=$('one'),right=$('two')
 if(left.value===right.value){
  if(changed==='one')right.value=B?.key!==left.value?B.key:A.key
  else left.value=A?.key!==right.value?A.key:B.key
 }
 A=S.series.find(s=>s.key===left.value);B=S.series.find(s=>s.key===right.value)
 if(!A||!B||A===B)throw Error('Invalid pair')
 document.body.dataset.selection=[S.id,A.key,B.key].join('/')
 const a=facts(A),b=facts(B),n=S.dates.length
 txt('runDates',shortMonth(S.dates[0])+' – '+shortMonth(S.dates.at(-1))+'  ·  '+n+' months')
 txt('end',usd(a.last));txt('gain',move(a.last-40000)+' overall');tint('gain',a.last-40000)
 txt('average',move(a.mean));txt('ratio',a.mean<0?'Average monthly loss':pct(100*a.mean/4000)+' of the $4,000 goal')
 txt('drop',A.drop>0?'−'+pct(A.drop*100):'0%');tint('drop',-A.drop)
 txt('loss',a.losses+' losing '+(a.losses===1?'month':'months'))
 txt('edge',move(a.last-b.last));tint('edge',a.last-b.last)
 txt('alternate',usd(b.last)+' at comparison end')
 txt('firstLabel',A.label);txt('secondLabel',B.label)
 txt('why',S.label);txt('mainNote',A.asset_note);txt('compNote',B.asset_note)
 txt('caution',S.note)
 $('compTable').replaceChildren()
 for(const [label,fn]of [
  ['Average per month',(a)=>move(a.mean)],['Peak-to-trough drop',(a,t)=>pct(t.drop*100,2)],['Worst month',(a)=>move(a.min)],['Best month',(a)=>move(a.max)],
  ['$4k gain months',(a)=>a.hit+' / '+n],['12 months gaining $48k¹',a=>a.years+' / '+(n-11)],
  ['Trade costs',(a,t)=>usd(t.fees)],['Full exits',(a,t)=>fmt(t.closures)]
 ])addRow('compTable',[label,fn(a,A),fn(b,B)])
 $('annual').replaceChildren()
 for(let j=0;j<n;j+=12){
  const end=Math.min(j+12,n),v=t=>t.values[end-1]-(t.values[j-1]??40000)
  addRow('annual',[S.dates[j].slice(0,4)+(end-j<12?' · '+(end-j)+' mo':''),move(v(A)),move(v(B)),usd(4000*(end-j),0)])
 }
 plot();inspect(current())
}
function inspect(k){
 const n=S.dates.length,i=Math.max(0,Math.min(n-1,k)),v=A.values[i],w=B.values[i],d=shortMonth(S.dates[i])
 $('month').value=i;$('date').value=i
 $('month').setAttribute('aria-valuetext',d+' · '+usd(v)+' compared with '+usd(w))
 $('prev').disabled=i===0;$('next').disabled=i===n-1
 txt('oneRead',usd(v));txt('twoRead',usd(w))
 txt('monthOne',move(v-(A.values[i-1]??40000))+' in '+d)
 txt('monthTwo',move(w-(B.values[i-1]??40000))+' in '+d)
 const trail=i>=11?v-(A.values[i-12]??40000):null,need=40000+4000*(i+1)
 txt('yearRead',trail===null?'Too early':move(trail))
 txt('yearGap',trail===null?(11-i)+' more '+(i===10?'month':'months')+' needed':trail>=48000?'Cleared $48,000':usd(48000-trail)+' short of $48k')
 txt('needed',usd(need,0));txt('needGap',usd(Math.abs(v-need))+(v>=need?' above':' below')+' target')
 txt('description',d+' · Strategy '+usd(v)+' · Comparison '+usd(w)+' · Difference '+move(v-w))
 if(graph){
  const x=graph.x(i+1)
  for(const a of ['x1','x2'])$('cross').setAttribute(a,x)
  for(const [id,y]of [['markA',v],['markB',w]]){$(id).setAttribute('cx',x);$(id).setAttribute('cy',graph.y(y))}
 }
}
const SVG=(name,attrs,parent,s)=>{
 const e=document.createElementNS('http://www.w3.org/2000/svg',name)
 Object.entries(attrs).forEach(([k,v])=>e.setAttribute(k,String(v)))
 if(s!==undefined)e.textContent=s
 parent.append(e);return e
}
function plot(){
 const canvas=$('paths'),W=canvas.clientWidth,H=canvas.clientHeight
 if(W<120||H<80)return
 canvas.setAttribute('viewBox','0 0 '+W+' '+H);canvas.replaceChildren()
 const n=S.dates.length,goal=$('onTarget').checked,pad=W<470?39:54,right=W-9,top=17,base=H-26
 const xs=i=>pad+i*(right-pad)/n
 const max=Math.max(40000,...A.values,...B.values,goal?40000+4000*n:0)
 const raw=max/4,e=10**Math.floor(Math.log10(raw)),step=Math.ceil(raw/e*2)/2*e,roof=4*step
 const ys=v=>base-(base-top)*v/roof
 graph={x:xs,y:ys,idx:px=>Math.round((px-pad)*n/(right-pad))-1}
 const defs=SVG('defs',{},canvas),grad=SVG('linearGradient',{id:'glow',x1:0,x2:0,y1:0,y2:1},defs)
 for(const [o,a] of [[0,.19],[1,.01]])SVG('stop',{offset:o,'stop-color':'#91f3c9','stop-opacity':a},grad)
 for(let j=0;j<=4;j++){
  const y=ys(j*step)
  SVG('line',{x1:pad,x2:right,y1:y,y2:y,stroke:'#303b44','stroke-dasharray':j?'3 4':'none'},canvas)
  SVG('text',{x:pad-7,y:y+4,'text-anchor':'end'},canvas,j?'$'+(step*j/1000)+'k':'$0')
 }
 const labels=W>750?6:W>475?4:2
 for(let i=0;i<=labels;i++){
  const j=Math.round((n-1)*i/labels)
  SVG('text',{x:xs(j+1),y:H-4,'text-anchor':i===0?'start':i===labels?'end':'middle'},canvas,shortMonth(S.dates[j]))
 }
 const coords=t=>[40000,...t].map((v,i)=>xs(i).toFixed(2)+' '+ys(v).toFixed(2)).join(' L')
 const line=(d,c,w,dash='none')=>SVG('path',{d:'M'+d,fill:'none',stroke:c,'stroke-width':w,'stroke-dasharray':dash,'stroke-linecap':'round','stroke-linejoin':'round'},canvas)
 const pathA=coords(A.values)
 SVG('path',{d:'M'+pathA+' L'+right+' '+base+' L'+pad+' '+base+' Z',fill:'url(#glow)'},canvas)
 if(goal)line(coords(S.dates.map((d,i)=>40000+4000*(i+1))),'#ffd48c',1.8,'7 5')
 line(pathA,'#91f3c9',2.5);line(coords(B.values),'#a0bcff',2,'5 4')
 SVG('line',{id:'cross',x1:0,x2:0,y1:top-2,y2:base,stroke:'#97a6b7','stroke-dasharray':'3 4'},canvas)
 for(const [id,col,r]of [['markA','#91f3c9',5],['markB','#a0bcff',3.5]])SVG('circle',{id,fill:col,r,stroke:'#102027','stroke-width':1.7},canvas)
 inspect(current())
}
function atChart(e){
 if(!graph)return
 const rect=$('paths').getBoundingClientRect()
 inspect(graph.idx(e.clientX-rect.left))
}
$('paths').addEventListener('pointermove',e=>{if(e.pointerType==='mouse'||e.buttons)atChart(e)})
$('paths').addEventListener('pointerdown',atChart)
$('month').addEventListener('input',()=>inspect(current()))
$('date').addEventListener('change',()=>inspect(Number($('date').value)))
$('prev').addEventListener('click',()=>inspect(current()-1))
$('next').addEventListener('click',()=>inspect(current()+1))
$('onTarget').addEventListener('change',plot)
$('study').addEventListener('change',changeStudy)
for(const id of ['one','two'])$(id).addEventListener('change',()=>present(id))
new ResizeObserver(()=>plot()).observe($('paths'))
function hurdle(){
 const r=dataset.larger.find(t=>t.capital===Number($('capital').value))
 txt('yearRate',pct(r.gain_hurdle_pct,0));txt('flatRate',pct(r.monthly_with_draws_pct,Number(r.monthly_with_draws_pct)%1?1:0))
 txt('hurdleText','With all gains retained you would need to end at '+usd(r.capital+48000,0)+'. If returns matched that monthly payout rate and you kept all the gains, the account would grow by '+pct(r.effective_annual_with_draws_pct,2)+' over a year.')
}
function locked(){
 const r=dataset.allocated.find(t=>t.reserve_pct===Number($('protected').value)&&t.private_pct===Number($('private').value))
 for(const [k,val,name]of [['Free',r.liquid_strategy,'public'],['Cash',r.protected,'reserve'],['Lock',r.illiquid,'private']]){
  $('bar'+k).style.width=Number(val)/400+'%'
  txt(({Free:'freeSum',Cash:'cashSum',Lock:'privateSum'})[k],usd(Number(val),0)+' '+name)
 }
 txt('basis',pct(r.need_at_cost_pct,2));txt('liquid',pct(r.need_for_liquid_end_pct,2))
 txt('liquidityNote','¹ Counting the private holding at its purchase price leaves '+usd(Number(r.accessible_if_at_cost_target_met),0)+' available at that goal. The second test counts cash and the sale of public investments only.')
}
function scenario(){
 const k=$('scenario').value,r=dataset.examples[k],n=r.start==='2021-01'?66:114,spend=n-60
 txt('hAvg',usd(r.average_gain));txt('hPaid',usd((r.allocated-r.available_shortfall+r.external_spent)/spend))
 txt('hDates',n+' months through Jun 2026');txt('hPeriod',spend+' spending months')
 txt('hGain',move(r.average_gain*n));txt('hAllocated',move(-r.allocated))
 txt('hFinal',usd(r.final_cash));txt('hDirect',usd(r.external_spent,0));
 txt('hRelease',usd(r.allocated-2000,0))
 txt('hTotal',usd(r.allocated-2000+r.external_spent,0))
 txt('hDrop','−'+pct(r.drawdown*100))
 txt('hWhy',({
  original:'Selected after seeing the result. The worst rolling year lost $115,023.',
  cash_rolling:'The test moved to cash for June 2025 through May 2026, the strongest rolling year, identified with hindsight.',
  cash_calendar:'The test moved to cash for 2025, the strongest calendar year, identified with hindsight.',
  higher_costs:'Higher assumed execution costs reduce the average gain below $4,000.',
  fresh_2021:'Starting four years later leaves just six spending months. The two periods overlap.'
 })[k]+' This is an illustration before personal investment taxes and currency conversion.')
}
function market(i){
 all('[data-market]').forEach(n=>{const yes=n.dataset.market===String(i);n.setAttribute('aria-pressed',String(yes));$(n.getAttribute('aria-controls')).hidden=!yes})
}
function pane(name,top=false){
 const n=$(name)
 if(!n?.classList.contains('pane'))return
 all('.pane').forEach(p=>p.hidden=p!==n)
 all('#pages a').forEach(a=>{if(a.hash==='#'+name)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current')})
 if(name==='compare')plot()
 if(top)window.scrollTo(0,0)
}
for(const id of ['protected','private']){const values=[...new Set(dataset.allocated.map(x=>x[id==='protected'?'reserve_pct':'private_pct']))].sort((a,b)=>a-b)
 pick(id,values.map(k=>[k,usd(k*400,0)]),id==='private'?10:0)
 $(id).addEventListener('change',locked)
}
pick('capital',dataset.larger.map(r=>[r.capital,usd(r.capital,0)]),40000)
$('capital').addEventListener('change',hurdle)
$('scenario').addEventListener('change',scenario)
all('[data-market]').forEach(b=>b.addEventListener('click',()=>market(b.dataset.market)))
for(const a of all('#pages a'))a.addEventListener('click',e=>{
 if(e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return
 e.preventDefault()
 if(location.hash!==a.hash)history.pushState(null,'',a.hash)
 pane(a.hash.slice(1),true)
})
function route(){pane(location.hash.slice(1)||'compare')}
window.addEventListener('popstate',route);window.addEventListener('hashchange',route)
pick('study',dataset.studies.map(s=>[s.id,s.label]),254)
for(const [key,cash] of Object.entries(dataset.small))txt(key,usd(cash))
changeStudy();locked();scenario();hurdle();route()
