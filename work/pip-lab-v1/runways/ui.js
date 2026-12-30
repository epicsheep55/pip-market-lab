const get=id=>document.getElementById(id),v=id=>get(id).value,put=(id,s)=>get(id).textContent=s
const visible=(x,p=0)=>x.toLocaleString('en-US',{minimumFractionDigits:p,maximumFractionDigits:p})
const money=(x,p=2)=>'$'+visible(x,p)
const exact=x=>money(x/100),limit=400000
const years=[5,10,15,20,30],savings=[0,500,1000,2000]
const menus=['method','saving','years','spend','limit','cost','path','window']
const historyRows=new Map(dataset.rows.map((row)=>[row[0],row.slice(1)]))
const readable={
 Balanced:'Annual mix of US stocks and 10-year Treasury returns.',
 Equity:'US stock history including dividends.',
 Reserve:'US stocks while saving. Then 70% stocks and 30% three-month Treasury bills.',
 NoEquity:'40% Treasury bills, 30% Treasury bonds and 30% Baa corporate bonds.',
 Cash:'Idle US dollars with no interest. Inflation changes their spending power.'
}
const constraints=[
 'Withdrawals can consume the entire account. No borrowing.',
 'After each annual withdrawal and at the final close, keep the original $40,000 plus all deposits.',
 'Keep total contributions after each annual withdrawal. Finish with at least that amount and at least the balance when spending began.'
]
const names=['Spend to zero','Keep contributions','Keep both']
for(const a of savings)get('saving').add(new Option(money(a,0),a))
for(const a of years)get('years').add(new Option(String(a),a))
function addRow(target,items,highlight=false){
 const tr=document.createElement('tr')
 items.forEach((item,k)=>{const c=document.createElement(k?'td':'th');if(!k)c.scope='row';c.textContent=item;tr.append(c)})
 if(highlight)tr.className='selected'
 get(target).append(tr)
}
for(const [start,first,last,cap,rev]of dataset.special)addRow('twins',[first+'–'+last,exact(cap),exact(rev)])
let outside=0
const choices=[...document.querySelectorAll('.covers button')]
const isCompact=window.matchMedia('(max-width:500px)')
function line(y,s){
 const k=[v('method'),v('cost'),v('path'),y,v('spend'),s,v('window')].join('|')
 const row=historyRows.get(k)
 if(!row)throw Error('Incomplete study')
 return {key:k,first:row[0],last:row[1],n:row[2],capital:row[3],cases:row.slice(4),main:row[4+Number(v('limit'))]}
}
function bills(u){
 const i=outside/1000,p=u.main[4+i]
 choices.forEach(b=>b.setAttribute('aria-pressed',String(Number(b.dataset.income)===outside)))
 put('passed',p+' of '+u.n)
 put('perN',u.n===1?'historical period':'historical periods')
 get('filled').style.width=p/u.n*100+'%'
 put('success','Each qualifying period needed at least '+money(4000-outside,0)+' a month from investments for '+v('spend')+' years under this rule.')
 put('outside',outside===0?'This test counts no work income for bills after saving.':'Outside work would need to supply another '+money(outside*12,0)+' each year after costs. No more deposits during spending.')
 put('warnings',u.n===1?'Only one nonoverlapping period fits. Its outcome gives no evidence about other starting dates.':v('window')==='separate'?'These periods are consecutive and share no calendar years. Very few fit in a single history.':'These starts overlap. They use many of the same years and cannot tell you the odds of success.')
}
function countPeriod(n){return n+(n===1?' period':' periods')}
function render(){
 const y=Number(v('years')),x=Number(v('saving')),j=Number(v('limit')),u=line(y,x)
 document.body.dataset.selection=u.key+'|'+j
 const [q1,q2,q3,fail]=u.main
 const medianFailed=fail>=Math.ceil(u.n/2)
 const use=Math.min(q2,limit)
 put('scope',u.n===1?u.first+' start · 1 period':u.first+'–'+u.last+' starts · '+countPeriod(u.n))
 put('recipe',get('method').selectedOptions[0].text+' · '+money(x,0)+' saved monthly for '+y+' years · '+v('spend')+' spending years · '+names[j])
 put('rule',readable[v('method')]);put('limitText',constraints[j])
 get('arc').setAttribute('stroke-dasharray',(100*use/limit)+' 100')
 put('fraction',use>0&&use<200?'<0.1%':use>399799&&use<limit?'>99.9%':visible(100*use/limit,use===0||use===limit?0:1)+'%')
 put('support',exact(use))
 put('short',medianFailed?'Floor failed':exact(limit-use))
 let message=''
 if(medianFailed)message='The wealth rule fails in at least half the histories even without withdrawals. Earning the full $4,000 elsewhere would cover bills but could not undo those capital losses.'
 else if(q2>=limit)message='The middle limit of '+exact(q2)+' covers the full target in hindsight. Other histories could be weaker.'
 else message='At the middle investment limit, '+exact(limit-use)+' would still need to come from outside the portfolio each month.'
 put('caption',message)
 put('paid',money(40000+12*y*x,0));put('wealth',money(u.capital/100,0));get('wealth').title='Middle starting wealth '+exact(u.capital);put('fails',fail+' / '+u.n)
 bills(u)
 put('what',names[j])
 put('picked',money(x,0)+' saved monthly for '+y+' years · '+(medianFailed?'No valid middle draw':exact(q2)+' of monthly capacity')+' · '+countPeriod(u.n))
 put('different',({
 all:'Longer waits leave fewer complete starting dates. Select common starts to keep the same launch years.',
 common:'All cells use the same 47 starts. Saving longer still changes which years pay the bills.',
 late:'All starts from 1958 with enough observations to finish. Each cell can have a different last launch.',
 separate:'Each cell starts in 1928 and then uses the next available complete period with no shared years. Sample sizes differ.'
 })[v('window')]+' A dash marks a middle period that failed even at zero withdrawals. The grid credits it with $0.')
 put('quartiles','A quarter of the way through the ordered limits, the amount was '+exact(q1)+'. Three quarters of the way through, it was '+exact(q3)+'. Amounts are before the goal cap.')
 get('limits').replaceChildren()
 u.cases.forEach((t,k)=>addRow('limits',[names[k],t[3]>=Math.ceil(u.n/2)?'—':exact(t[1]),t[4]+' / '+u.n],j===k))
 for(const b of get('map').querySelectorAll('button')){
  const a=Number(b.dataset.x),time=Number(b.dataset.y),r=line(time,a),q=r.main,empty=q[3]>=Math.ceil(r.n/2)
  const active=a===x&&time===y
  b.tabIndex=active?0:-1;b.setAttribute('aria-pressed',String(active))
  b.className=empty?'limited':q[1]>=limit?'complete':''
  b.textContent=empty?'—':q[1]>0&&q[1]<100?'<$1':q[1]>=399950&&q[1]<400000?'<$4k':q[1]>=1000000?'$'+visible(q[1]/100000,1)+'k':money(q[1]/100,0)
  b.title=money(a,0)+' saved each month for '+time+' years. '+(empty?'No feasible middle draw':exact(q[1])+' per month')+'. '+countPeriod(r.n)+'.'
  b.setAttribute('aria-label',b.title)
 }
 for(const b of get('map').querySelectorAll('.y'))b.textContent=b.dataset.label+(isCompact.matches?' saved monthly':'')
}
function grid(){
 const label=(s,c='')=>{const b=document.createElement('span');b.className=c;b.textContent=s;b.dataset.label=s;get('map').append(b)}
 label('Saved / mo','first')
 for(const y of years)label(y+' yrs')
 for(const x of savings){
  label(money(x,0),'y')
  for(const y of years){
   const b=document.createElement('button')
   b.dataset.x=x;b.dataset.y=y
   b.addEventListener('click',()=>{get('saving').value=x;get('years').value=y;render()})
   b.addEventListener('keydown',e=>{
    const change={ArrowRight:1,ArrowLeft:-1,ArrowUp:-5,ArrowDown:5}
    const buttons=[...get('map').querySelectorAll('button')]
    const index=e.key==='Home'?0:e.key==='End'?19:buttons.indexOf(b)+change[e.key]
    if(!Number.isFinite(index))return
    e.preventDefault();if(buttons[index])buttons[index].focus()
   })
   get('map').append(b)
  }
 }
}
function preset(id){
 let vals=['Balanced',1000,15,10,2,'Base','observed','all']
 if(id==='lump')vals[1]=0
 if(id==='hard'){vals[5]='Stress';vals[6]='replace'}
 if(id==='longer')vals[2]=20
 menus.forEach((tag,i)=>get(tag).value=vals[i])
 outside=0;render()
}
choices.forEach(b=>b.addEventListener('click',()=>{outside=Number(b.dataset.income);bills(line(v('years'),v('saving')))}))
document.querySelectorAll('.quick button').forEach(b=>b.addEventListener('click',()=>preset(b.id)))
menus.forEach(k=>get(k).addEventListener('change',render))
isCompact.addEventListener('change',render)
grid();preset('base')
