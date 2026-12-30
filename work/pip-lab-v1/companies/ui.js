const $=id=>document.getElementById(id)
const set=(id,val)=>{$(id).textContent=val}
const fmt=(c,n=0)=>(c<0?'−':'')+'$'+(Math.abs(c)/100).toLocaleString('en-US',{minimumFractionDigits:n,maximumFractionDigits:n})
const signed=(c,n=0)=>c>0?'+'+fmt(c,n):fmt(c,n)
function amount(id,c,style=false,precision=0){
 set(id,(style?signed:fmt)(c,precision))
 $(id).title=fmt(c,2)
 $(id).classList.toggle('down',style&&c<0)
 $(id).classList.toggle('up',style&&c>0)
}
const monthLabel=d=>'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ')[Number(d.slice(5))-1]+' '+d.slice(0,4)
const pct=b=>(b/100).toFixed(2)+'%'
const {dates,grid,picks,effects}=dataset
let len=12,isLog=false,player,rule,ref,selected=0
const $mark=(id,state)=>$(id).setAttribute('aria-pressed',String(state))
const place=(id,title,value)=>$(id).add(new Option(title,value))
const names={
 first:['The original five','Buy the January 2016 choices once at equal weights, then let them move.'],
 broad:['All eligible companies','Hold all complete histories with equal January allocations. This group changes over time.'],
 qqq:['QQQ fund','Invest once and hold the Nasdaq 100 fund. This comparison uses the same starting amount and costs.'],
 cash:['Idle dollars','Leave the original $40,000 in cash with no interest.'],
 named:['Hindsight · two companies','Start half in NVIDIA and half in Alphabet A, chosen after seeing the outcome. Never reset the weights.']
}
function describe(){
 if(names[rule])return names[rule]
 const freq=rule.startsWith('resize')?'Reset the five equal weights every month.':'Reset to equal weights each January.'
 if(rule.endsWith('no_named'))return ['Exclude the two named companies','Skip NVDA and GOOGL before ranking the prior year’s returns. '+freq]
 if(rule.endsWith('no_best'))return ['Hindsight · exclude three winners','Skip NVDA, AMD and MU, identified from the whole period. '+freq]
 return ['Five leaders by prior-year return','Each January, choose the five biggest gains from the available list. '+freq]
}
function setup(){
 rule=$('method').value
 const cost=$('friction').value
 player=grid[rule+'|'+cost];ref=grid['qqq|'+cost]
 const parts=describe()
 set('name',parts[0]);set('rule',parts[1])
 const [end,fees,neg,pos,dd,sells,wdate,loss,peak,trough,peakWeight,stock,day]=player.full
 set('concentration',stock?stock+' · '+pct(peakWeight):'Cash only')
 set('concWhen',stock?day:'')
 $('concentration').classList.toggle('gold',peakWeight>5000)
 amount('ending',end);amount('average',(end-4000000)/126,true)
 set('positive',pos+' of 126');set('negative',neg+' of 126')
 set('risk',pct(dd));$('risk').title=dd?peak+' to '+trough:'No decline'
 $('risk').classList.toggle('down',dd>0)
 set('worstWhen',monthLabel(wdate));amount('worst',loss,true)
 amount('fees',fees,false,2);set('exits',sells)
 const a=player.trend[119][0],b=end-a
 set('contrast','At December 2025 the account held '+fmt(a)+'. It gained '+fmt(b)+' over the next six months.')
 if(b<=0)set('contrast','At December 2025 the account held '+fmt(a)+'. The following six months '+(b===0?'made no difference.':'reduced it by '+fmt(-b)+'.'))
 set('report',parts[0]+'. Full history ended at '+fmt(end)+'. '+neg+' losing months.')
 inspect();fresh()
}
function inspect(){
 const i=Number($('cursor').value),d=dates[i],yr=d.slice(0,4)
 const [cash,net,fees,low,high]=player.trend[i]
 const v=ref.trend[i][0]
 const lab=monthLabel(d)
 set('at',lab+' · estimated balance')
 $('cursor').setAttribute('aria-valuetext',lab+' '+fmt(cash,2))
 amount('balance',cash);amount('net',net,true)
 set('inspect',lab+' · QQQ '+fmt(v)+' · Daily closes for this account ranged from '+fmt(low)+' to '+fmt(high)+'.')
 let symbols=[],note=''
 if(rule==='cash')note='Idle US dollars. No stocks held.'
 else if(rule==='qqq'){symbols=['QQQ'];note='Single fund comparison.'}
 else if(rule==='named'){symbols=['NVDA','GOOGL'];note='Two-company example chosen with hindsight.'}
 else if(rule==='broad')note=picks[yr+'|all'][1]+' eligible companies in '+yr+'.'
 else{
  const k=rule==='first'?'2016':yr
  const g=rule.endsWith('no_named')?'no_named':rule.endsWith('no_best')?'no_best':'all'
  const a=picks[k+'|'+g]
  symbols=a[0];note=k+' selection from '+a[1]+' companies with complete prior histories.'
 }
 $('selected').replaceChildren(...symbols.map(t=>{const x=document.createElement('span');x.textContent=t;return x}))
 $('selected').hidden=!symbols.length
 set('basket',note)
 for(const [k,t] of [['last',125],['before',119],['january',11]])$mark(k,i===t)
 draw()
}
const ns='http://www.w3.org/2000/svg'
function draw(){
 const svg=$('history'),w=svg.clientWidth,h=svg.clientHeight
 if(!w||!h||!player)return
 const v=Number($('cursor').value),g=56,end=w-6
 const scale=isLog?Math.log:x=>x
 const labels=n=>n>=1e8?'$'+(n/1e8).toFixed(2)+'m':n>=1e5?'$'+(n/1e5).toFixed(n>5e6?0:1)+'k':fmt(n)
 const x=i=>g+(end-g)*(i+1)/126
 const u=player.trend.map(r=>r[0]),b=ref.trend.map(r=>r[0])
 const hi=scale(Math.max(...u,...b,4000000)*1.08)
 const lo=isLog?scale(Math.min(...u,...b,4000000)*.89):0
 const y=q=>10+(h-24)*(1-(scale(q)-lo)/(hi-lo))
 svg.replaceChildren()
 function add(name,obj,text){
  const el=document.createElementNS(ns,name)
  for(const [k,n]of Object.entries(obj))el.setAttribute(k,n)
  if(text!=null)el.textContent=text
  svg.appendChild(el)
 }
 const rows=4
 for(let j=0;j<=rows;j++){
  const t=lo+(hi-lo)*j/rows,p=isLog?Math.exp(t):t,cy=y(p)
  add('line',{x1:g,x2:end,y1:cy,y2:cy,stroke:'#34414a','stroke-width':1})
  add('text',{x:g-7,y:cy+4,fill:'#afbcc6','font-size':11,'text-anchor':'end'},labels(p))
 }
 const points=a=>[4000000,...a].map((z,i)=>(i?'L':'M')+x(i-1)+' '+y(z)).join('')
 add('path',{d:points(u)+'L'+end+' '+(h-14)+'H'+g+'Z',fill:'#77edc3','fill-opacity':.065})
 for(const [a,col,style] of [[b,'#a0bcff','4,3'],[u,'#91f3c9','none']]){
  add('path',{d:points(a),stroke:col,'stroke-width':style==='none'?2.6:1.8,fill:'none','stroke-linejoin':'round','stroke-dasharray':style})
 }
 add('line',{x1:x(v),x2:x(v),y1:6,y2:h-10,stroke:'#c4d4de','stroke-width':1,'stroke-dasharray':'2,3'})
 for(const [a,col]of [[b,'#a0bcff'],[u,'#91f3c9']])add('circle',{cx:x(v),cy:y(a[v]),r:4.4,fill:col,stroke:'#141b22','stroke-width':1.6})
 svg.setAttribute('aria-label','Account in '+monthLabel(dates[v])+', '+fmt(u[v])+'. QQQ '+fmt(b[v])+'. '+(isLog?'Logarithmic':'Linear')+' scale. Use slider for another date.')
}
function pick(i){$('cursor').value=i;inspect()}
function fromPointer(e){
 const rect=$('history').getBoundingClientRect()
 pick(Math.min(125,Math.max(0,Math.round((e.clientX-rect.left-56)*126/(rect.width-62))-1)))
}
$('history').addEventListener('pointerdown',fromPointer)
$('history').addEventListener('pointermove',e=>{if(e.buttons===1&&e.pointerType==='mouse')fromPointer(e)})
$('scale').addEventListener('click',()=>{isLog=!isLog;$mark('scale',isLog);draw()})
$('cursor').addEventListener('input',inspect)
for(const [id,i]of [['january',11],['before',119],['last',125]])$(id).addEventListener('click',()=>pick(i))
new ResizeObserver(draw).observe($('history'))
function trial(i){
 const [idx,cash,fee,neg,pos,dd,x,wd,loss,pass]=player['a'+len][i]
 selected=idx
 $('date').value=String(i)
 for(const [j,b]of [...$('blocks').children].entries())b.classList.toggle('chosen',i===j)
 const title=monthLabel(dates[i])+' – '+monthLabel(dates[i+len-1])
 set('trial',title+' ended at '+fmt(cash,2)+' ('+signed(cash-4000000)+'). '+neg+' losing months, '+pos+' gaining $4k+. Peak decline '+pct(dd)+'. '+(pass?'Reached target.':'Missed target.'))
}
function fresh(){
 $mark('months12',len===12);$mark('months16',len===16)
 const src=player['a'+len],sorted=src.slice().sort((a,b)=>a[1]-b[1])
 const hits=src.reduce((a,b)=>a+b[9],0)
 set('hurdle',fmt(4000000+len*400000));set('passed',hits+' of '+src.length)
 amount('low',sorted[0][1]);amount('high',sorted.at(-1)[1]);amount('middle',sorted[Math.floor(src.length/2)][1])
 $('date').replaceChildren();$('blocks').replaceChildren()
 for(const [i,v]of src.entries()){
  place('date',monthLabel(dates[i]),i)
  const b=document.createElement('div')
  b.className=v[9]?'gain':v[1]>=4000000?'earn':'loss'
  b.title=monthLabel(dates[i])+' · '+fmt(v[1],2);b.onclick=()=>trial(i)
  $('blocks').appendChild(b)
 }
 $('lowest').onclick=()=>trial(sorted[0][0])
 $('highest').onclick=()=>trial(sorted.at(-1)[0])
 $('other').replaceChildren(...player.annual.slice().sort((x,y)=>x[0]-y[0]).map(([i,n,amt])=>{
   const f=document.createElement('div'),l=document.createElement('span'),num=document.createElement('strong'),p=document.createElement('p')
   l.textContent=monthLabel(dates[i])+' – '+monthLabel(dates[i+n-1])
   num.textContent=fmt(amt,2);p.textContent=signed((amt-4000000)/n,2)+' per month on average'
   f.append(l,num,p);return f
 }))
 trial(Math.min(selected,src.length-1))
}
for(const i of [12,16])$('months'+i).onclick=()=>{len=i;fresh()}
$('date').onchange=e=>trial(Number(e.target.value))
$('initial').onclick=()=>trial(0)
for(const id of ['method','friction'])$(id).onchange=setup
function omitted(){
 const [n,cash]=effects[Number($('omit').value)]
 amount('without',cash)
 const gap=cash-10400000
 set('damage',fmt(Math.abs(gap),2)+(gap>=0?' above':' short of')+' the $104,000 target.')
}
for(const [i,[name]]of effects.entries())place('omit',name,i)
$('omit').onchange=omitted
omitted();setup()
