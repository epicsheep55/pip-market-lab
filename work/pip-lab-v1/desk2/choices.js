'use strict'
const $=id=>document.getElementById(id)
const model=JSON.parse($('data').textContent)
const labels={cash:'Cash',fixed:'Four-day hold',leader:'Recent leader',positive:'Positive leader',resilient:'Resilient leader',proof:'Require 100 sales',retire:'Pause after a loss',exclude:'Hold without ZEC'}
const methods={
 cash:'Keep the $8 in cash and earn no interest.',
 fixed:'Use the same four-day rule every month. Skip any signal whose planned sale falls in the next month.',
 leader:'Choose the best total after standard costs, even if every available rule lost.',
 positive:'Choose the best six-month result only if the total was positive.',
 resilient:'Require three positive months, a gain without the best sale and a profit at higher costs.',
 proof:'Require resilience plus 100 past practice sales and a better total than six monthly SOL comparisons.',
 retire:'Choose a positive leader. Suspend the last choice for one month after a loss in its latest practice month.',
 exclude:'Run the same four-day rule with ZEC removed before each selection. Another asset may take its place.'}
const reserves={no_split:'Keep all gains available to Growth.',immediate:'Set aside a share of every new settled high, starting above $8. The Growth ceiling is the square root of eight times that high.',delayed:'Reinvest through $16. Then limit Growth to the square root of 16 times the new high.',marginal20:'Reinvest through $16. Keep 20¢ of each extra dollar in Growth and protect 80¢.',example_fit:'Reinvest through $16, then keep about 40.48¢ per extra dollar up to $100 and 5.56¢ after that.'}
const months=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']
const pretty=s=>months[Number(s.slice(5))-1]+' '+s.slice(0,4)
const usd=(x,d=2)=>x==null?'Unknown':(x<0?'−':'')+'$'+(Math.abs(x)/1e6).toFixed(d)
const net=x=>x==null?'Unknown':(x>0?'+':'')+usd(x,x!==0&&Math.abs(x)<5000?4:2)
const shade=x=>x==null?'unclear':x<0?'bad':x>0?'good':''
const tag=x=>'<span class="'+shade(x)+'">'+net(x)+'</span>'
const amount=n=>n==null?null:n+8e6
const fig=(a,b)=>'<div class="fig"><span>'+a+'</span><b>'+b+'</b></div>'
const say=(id,text)=>$(id).textContent=text
const show=(id,html)=>$(id).innerHTML=html
const active=(e,t)=>e.setAttribute('aria-pressed',String(t))
let state={mode:'fixed',cost:'standard',pos:0},panel,paths,trial
function dateLabel(t){return new Date(t*1000).toISOString().slice(0,16).replace('T',' ')+' UTC'}
function focused(){
  panel=model.outcome[$('basket').value]
  paths=panel.portfolios.filter(x=>x.division===$('split').value&&x.scenario===state.cost)
  if(!paths.some(x=>x.policy===state.mode))state.mode='fixed'
  trial=paths.find(x=>x.policy===state.mode)
}
function firstView(){
 if(trial.first_gap)return trial.reports.length-1
 if(state.mode==='retire' && panel.basket==='majors')return panel.months.findIndex(q=>q.asof==='2025-12')
 return panel.months.length-1
}
function chart(){
 const h=174,w=Math.max($('chart').clientWidth,228),left=42,right=w-9
 const count=panel.months.length
 const values=[8e6,...trial.reports.filter(t=>t.net!=null).map(t=>t.settled)]
 const low=Math.min(7900000,...values)-45000,high=Math.max(8100000,...values)+45000
 const xx=i=>left+(right-left)*i/count,yy=v=>12+(high-v)*129/(high-low)
 const marks=[high,8e6,low].filter((n,i)=>i===1||Math.abs(yy(n)-yy(8e6))>=14)
 const points=values.map((n,i)=>xx(i)+','+yy(n)).join(' ')
 const area=xx(0)+','+yy(8e6)+' '+points+' '+xx(values.length-1)+','+yy(8e6)
 const line=(x,y,x2,y2,c)=>'<line x1="'+x+'" y1="'+y+'" x2="'+x2+'" y2="'+y2+'" stroke="'+c+'" stroke-dasharray="4 4"/>'
 let html='<svg role="img" aria-label="Month-end values in dollars. Use the calendar for precise results." viewBox="0 0 '+w+' '+h+'">'
 html+=marks.map(n=>line(left,yy(n),right,yy(n),n===8e6?'#8a9aa8':'#2a3c48')+'<text x="0" y="'+(yy(n)+4)+'">'+usd(n)+'</text>').join('')
 html+='<polygon points="'+area+'" fill="#86bfff" opacity=".11"/><polyline points="'+points+'" fill="none" stroke="#93beff" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>'
 if(trial.first_gap){
  const x=xx(values.length)
  html+='<rect x="'+x+'" width="'+(right-x)+'" height="132" y="10" fill="#ffcc86" opacity=".05"/>'+line(x,10,x,144,'#ffcc86')
  if(right-x>=64)html+='<text x="'+(x+5)+'" y="31" style="fill:#ffcc86">Unknown</text>'
 }
 html+=line(xx(state.pos+1),10,xx(state.pos+1),143,'#526c8c')
 html+=values.map((n,i)=>'<circle cx="'+xx(i)+'" cy="'+yy(n)+'" r="'+(i===state.pos+1?4.8:2.7)+'" fill="'+(i===state.pos+1?'#eff5f9':'#93beff')+'"><title>'+(i?pretty(panel.months[i-1].asof):'Starting cash')+' '+usd(n,4)+'</title></circle>').join('')
 html+='<text x="'+left+'" y="166">'+pretty(panel.months[0].asof)+'</text><text x="'+right+'" y="166" text-anchor="end">'+pretty(panel.months[count-1].asof)+'</text>'
 if(w>372)html+='<text x="'+xx(9)+'" y="166" text-anchor="middle">'+pretty(panel.months[8].asof)+'</text>'
 show('chart',html+'</svg>')
}
function detail(pos,focus=false){
 state.pos=pos
 const q=panel.months[pos]
 const selected=q.decision[state.mode]
 const row=trial.reports[pos]
 $('month').value=String(pos)
 $('back').disabled=pos===0
 $('next').disabled=pos===panel.months.length-1
 const btns=[...$('strip').children]
 btns.forEach((b,i)=>active(b,i===pos))
 if(focus)btns[pos].focus()
 const rule=selected?model.labels[selected-1]:'Cash'
 const suspended=state.mode==='retire'&&q.blocked?' '+model.labels[q.blocked-1]+' sat out after a loss in the prior rehearsal.':''
 const stat=q.rank[selected]
 const dateRange=pretty(q.earliest)+' – '+(pos?pretty(panel.months[pos-1].asof):pretty(q.asof.slice(0,5)+String(Number(q.asof.slice(5))-1).padStart(2,'0')))
 say('when','Before · '+dateRange)
 say('chosen',row?(selected?'Selected '+rule:'Hold cash'):'Research choice only · '+rule)
 let s=methods[state.mode]
 if(stat&&stat.net!=null)s+=' Prior practice returned '+net(stat.net)+' over '+stat.n+' completed sales at standard costs.'
 if(state.mode==='fixed'&&stat&&stat.net==null)s+=' Earlier practice had a missing price. This fixed control always selects the same rule.'
 if(!selected&&state.mode!=='cash')s+=' No eligible choice remained.'
 say('why',s+suspended)
 say('later','Outcome · '+pretty(q.asof))
 if(!row||row.net==null){
   const missing=trial.first_gap
   say('observed',row?'Position price missing':'Account stopped earlier')
   say('facts',missing.symbol+' lacked an hourly price for a possible stop at '+dateLabel(missing.unknown)+'. '+(row?'The position remains unresolved.':'The planned rule cannot be applied after that gap.'))
   show('cashflow',fig('Opening balance',row?usd(pos?trial.reports[pos-1].settled:8e6,4):'Unknown')+fig('Month change','Unknown')+fig('Growth','Unknown')+fig('Core last locked',usd(trial.locked,4)))
 }else{
   const a=row.audit
   say('observed',!row.closes?(selected?'Rule selected · no trade':'Stayed in cash'):row.closes+' '+(row.closes===1?'sale':'sales')+' · '+net(row.net)+' after costs')
   const skips=[]
   for(const [prop,txt] of Object.entries({overlap:'because a position was open',month_end:'too late in the month',too_small:'below size',no_entry:'missing entry'}))if(a[prop])skips.push(a[prop]+' '+txt)
   const explain=skips.length?' Skipped '+skips.join(', ')+'.':''
   say('facts',selected&&!a.signals?'The rule found no signal this month. No purchase or fee was recorded.':selected?(a.signals||0)+' signals. '+(a.time||0)+' timed sales and '+(a.stop||0)+' stops.'+explain:'No purchase, no trading fees and no interest. The balance carried forward.')
   show('cashflow',fig('Opening balance',usd(row.settled-row.net,4))+fig('Month change',tag(row.net))+fig('Growth at close',usd(row.settled-row.held,4))+fig('Core at close',usd(row.held,4)))
 }
 chart()
}
function dates(){
 let s='',options=''
 for(const [i,q] of panel.months.entries()){
  const row=trial.reports[i]
  const type=!row?'none':shade(row.net)
  const title=pretty(q.asof)+' · '+(row?net(row.net):'after missing price')
  s+='<button type="button" aria-label="'+title+'" title="'+title+'"><i class="'+type+'"></i>'+pretty(q.asof).slice(0,3)+'</button>'
  options+='<option value="'+i+'">'+pretty(q.asof)+'</option>'
 }
 $('strip').style.setProperty('--count',panel.months.length)
 show('strip',s)
 show('month',options)
 ;[...$('strip').children].forEach((el,i)=>el.onclick=()=>detail(i))
}
function gates(){
 const label={complete:'Every sale priced at standard and higher costs',history:'At least 100 completed sales',beats_cash:'Finished ahead of cash',beats_fixed:'Beat the four-day reference',beats_sol:'Beat one 62¢ SOL purchase',omit_best:'Profitable without the strongest sale',omit_month:'Profitable without the strongest month',resilient:'Profitable at higher costs'}
 const cells=Object.values(model.outcome).map(book=>{
  const tested=book.tests[state.mode]?.tests
  const base=book.portfolios.find(t=>t.division==='no_split'&&t.policy===state.mode&&t.scenario==='standard')
  return {tested,base}
 })
 function cell(g,k){
  if(!g.tested)return '<td>Outside test</td>'
  if(g.base.first_gap&&k!=='complete'&&k!=='history')return '<td class="unclear">Unknown</td>'
  if(k==='history'&&g.base.first_gap)return '<td class="unclear">'+g.base.closes+' before gap</td>'
  const status=g.tested[k]
  const label=k==='history'?String(g.base.closes)+' sales':status?'Pass':'Fail'
  return '<td class="'+(status?'good':'bad')+'">'+label+'</td>'
 }
 const table=Object.keys(label).map(k=>'<tr><th scope="row">'+label[k]+'</th>'+cells.map(g=>cell(g,k)).join('')+'</tr>').join('')
 say('gtitle','Why '+labels[state.mode]+' did not qualify')
 show('checks',table)
}
function render(selectNew=false,refocus=false){
 focused()
 const t=trial
 const loss=t.net==null
 if(selectNew || state.pos>=panel.months.length)state.pos=firstView()
 for(const el of $('fees').children)active(el,el.dataset.case===state.cost)
 say('choice',labels[t.policy])
 say('range',(panel.basket==='majors'?'Broad markets':'Solana tokens')+' · '+pretty(panel.months[0].asof)+' – '+pretty(panel.months.at(-1).asof))
 say('stamp',loss?'Price missing':t.closes?'Failed checks':'Stayed in cash')
 say('total',usd(amount(t.net)))
 show('delta',t.net==null?'':tag(t.net))
 say('sub',loss?'No final balance':t.closes?'after costs':'no interest')
 say('anchor',t.month_count+' of '+panel.months.length+' months priced')
 show('metrics',fig('Sales closed',t.closes)+fig('Costs on sales',usd(t.cost,3))+fig('Largest decline¹',usd(t.draw,3))+fig('Core locked¹',usd(t.locked,4)))
 const reason=loss?'This simulation stopped with an open '+t.first_gap.symbol+' position. Counting only the sales that finished would hide the missing outcome.':
   !t.closes?'This rule made no purchases. It preserved $8 with no return.':
   t.policy==='fixed'&&panel.basket==='majors'&&state.cost==='standard'?'One ZEC sale earned 71.1¢. Without it, these sales lost 63.3¢. A 0.15% worse price on each sale also erased the gain.':
   t.policy==='retire'&&panel.basket==='majors'?'In December 2025 the pause replaced the four-day rule with Adaptive mix. Review that month below to see its impact.':
   t.policy==='exclude'?'The rule had to choose again each time without ZEC. This changed which assets it bought and how long the account stayed invested.':
   t.net>0?'This cost setting produced a gain, but the choice failed the full comparison across both baskets and higher costs.':
   'Keeping the $8 in cash would have left '+usd(-t.net,3)+' more after trading costs.'
 say('reason',reason)
 say('nplans',paths.length+' rules')
 show('modes',paths.map(x=>'<button class="row" data-key="'+x.policy+'" aria-pressed="'+(x.policy===t.policy)+'"><span>'+labels[x.policy]+'</span><span>'+x.closes+'</span><span class="'+shade(x.net)+'">'+usd(amount(x.net))+'</span></button>').join(''))
 for(const b of $('modes').children)b.onclick=()=>{state.mode=b.dataset.key;render(true,true)}
 if(refocus)$('modes').querySelector('[aria-pressed=true]').focus({preventScroll:true})
 say('sol',usd(amount(panel.sol[state.cost])))
 say('passive','One 62¢ SOL purchase, held for the test and sold once. The rest stays in cash. ¹ Measured on closed sales only.')
 const current=model.fees.find(x=>x[0]===state.cost)
 say('costnote','The model charges '+(current[1]/100).toFixed(2)+'% and '+usd(current[2],current[2]<1000?5:4)+' per side. Stake up to 62¢, constrained by 10% of Growth. A stop can fill below its trigger.')
 say('reservenote',reserves[t.division]+' No account reached $16. This split cannot create income.')
 say('fragile',loss?'Missing prices block the final comparison. A later recorded price cannot reconstruct the stop that may have occurred.':
   !t.closes?'No completed sale means no evidence that this choice would earn a profit.':
   (t.winners?'Without the best winning sale, the change would be '+net(t.without_trade)+'. ':'No sale earned a profit. ')+
   (t.reports.some(q=>q.net>0)?'Without the best profitable month instead, '+net(t.without_month)+'.':'No month earned a profit, so the monthly check removes nothing.'))
 dates()
 detail(state.pos)
 gates()
}
$('basket').onchange=()=>render(true)
$('split').onchange=()=>render(false)
for(const el of $('fees').children)el.onclick=()=>{state.cost=el.dataset.case;render()}
$('month').onchange=()=>detail(Number($('month').value))
$('back').onclick=()=>detail(state.pos-1)
$('next').onclick=()=>detail(state.pos+1)
$('strip').onkeydown=e=>{
 if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
   e.preventDefault()
   detail(Math.min(Math.max(0,state.pos+(e.key==='ArrowLeft'?-1:1)),panel.months.length-1),true)
 }
}
$('reset').onclick=()=>{
 state={mode:'fixed',cost:'standard',pos:0}
 $('basket').value='majors'
 $('split').value='no_split'
 render(true)
}
render(true)
new ResizeObserver(chart).observe($('chart'))
document.fonts.ready.then(chart)
