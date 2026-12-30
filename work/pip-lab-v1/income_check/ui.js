const id=k=>document.getElementById(k)
const txt=(k,t)=>{id(k).textContent=t}
const usd=(v,d=0)=>(v<0?'−':'')+'$'+(Math.abs(v)/100).toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d})
const change=n=>(n>0?'+':'')+usd(n)
const labels='Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ')
const stamp=day=>labels[Number(day.slice(5,7))-1]+' '+day.slice(0,4)
const q=()=>id('cost').value
let selection,active,rows
function node(tag,label,style){
 const a=document.createElement(tag)
 if(label!==undefined)a.textContent=label
 if(style)a.className=style
 return a
}
const chosen=()=>Number(id('period').value)
function graph(){
 const svg=id('curve')
 const w=svg.clientWidth,h=svg.clientHeight,b=h-22
 if(!rows||w<140||h<50)return
 const vi=[active.before,...rows.map(r=>r[1])]
 const top=Math.max(...vi)
 const jump=top>20000000?7500000:top>15000000?5000000:top>7500000?4000000:2500000
 const ceil=jump*Math.ceil(top/jump)
 const x=n=>45+(w-61)*n/active.n,y=k=>b-(b-9)*k/ceil
 svg.replaceChildren()
 svg.setAttribute('viewBox',[0,0,w,h].join(' '))
 function add(type,params,text){
  const a=document.createElementNS(svg.namespaceURI,type)
  for(const [k,v]of Object.entries(params))a.setAttribute(k,v)
  if(text!==undefined)a.textContent=text
  svg.append(a)
  return a
 }
 const font={'font-size':11,fill:'#aabbc7','font-weight':630}
 for(let m=0;m<=ceil;m+=jump){
  add('path',{d:'M45 '+y(m)+' H'+(w-14),stroke:'#2d363e'})
  add('text',{...font,x:0,y:y(m)+4},m?'$'+m/100000+'k':'$0')
 }
 for(let t=0;t<=active.n;t+=12){
  add('text',{...font,x:x(t),y:h-4,'text-anchor':'middle'},t===0?'Start':rows[t-1][0].slice(0,4))
 }
 const line='M'+vi.map((v,i)=>x(i)+','+y(v)).join(' L')
 add('path',{d:line+' V'+b+' H45 Z',fill:'#83f1c6',opacity:0.065})
 add('path',{d:'M45 '+y(active.before)+' H'+(w-14),stroke:'#ffd48c','stroke-dasharray':'4 4','stroke-width':1.6})
 add('path',{d:line,fill:'none',stroke:'#83f1c6','stroke-width':2.3,'stroke-linecap':'round','stroke-linejoin':'round'})
 const at=chosen()
 add('path',{d:'M'+x(at)+' 10 V'+b,stroke:'#bbd2e0','stroke-dasharray':'2 3'})
 add('circle',{cx:x(at),cy:y(vi[at]),r:5,fill:'#83f1c6',stroke:'#0b1415','stroke-width':1.7})
}
function inspect(i){
 id('period').value=String(i)
 const [date,net,gain,cash,paid,due,claims,settle]=rows[i-1]
 const title=stamp(date)
 txt('focus',title)
 txt('cash',usd(cash))
 txt('payment',paid?usd(paid):'Missed')
 txt('monthend',usd(net))
 txt('after','Investment change '+change(gain)+'. '+(paid?'After payment, '+usd(cash-paid,2)+' was in cash.':'The payment was short by '+usd(400000-cash,2)+'.')+(due?' Sales worth '+usd(due)+' were still pending.':''))
 id('period').setAttribute('aria-valuetext',title)
 const buttons=id('tile').querySelectorAll('button')
 buttons.forEach((a,j)=>{a.setAttribute('aria-pressed',String(j===i-1));a.tabIndex=j===i-1?0:-1})
 graph()
}
function calendar(){
 const root=id('tile')
 root.replaceChildren()
 const heading=node('div','','tileRow')
 heading.append(node('span'))
 labels.forEach(m=>{const t=node('small',m);t.dataset.short=m[0];heading.append(t)})
 root.append(heading)
 for(let j=0;j<active.n;j+=12){
  const r=node('div','','tileRow')
  r.append(node('span',rows[j][0].slice(0,4)))
  for(let n=j;n<j+12;n++){
   const v=rows[n]
   const btn=node('button','',v[4]?'yes':'no')
   btn.type='button'
   btn.title=stamp(v[0])+(v[4]?' · Paid $4,000':' · Missed')
   btn.setAttribute('aria-label',btn.title)
   btn.addEventListener('click',()=>inspect(n+1))
   btn.addEventListener('keydown',ev=>{
    const delta={ArrowRight:1,ArrowLeft:-1,ArrowUp:-12,ArrowDown:12,Home:-100,End:100}[ev.key]
    if(!delta)return
    const next=Math.min(active.n,Math.max(1,n+1+delta))
    ev.preventDefault()
    inspect(next)
    root.querySelectorAll('button')[next-1].focus()
   })
   r.append(btn)
  }
  root.append(r)
 }
}
function jump(key){
 const [first,omit,cost,timing,last]=key.split('/')
 id('term').value=first+'-'+last
 id('roster').value=omit
 id('calendar').value=timing
 id('cost').value=cost
 render()
}
function compare(){
 const costs=q()
 txt('compareRate',id('cost').selectedOptions[0].textContent+' per order')
 const choices=[
 ['2022–25 · December buys','2022','none','DD','2025'],
 ['2021–24 · One year earlier','2021','none','DD','2024'],
 ['2021–25 · Five years of bills','2021','none','DD','2025'],
 ['2022–25 · End of January','2022','none','JJ','2025'],
 ['2022–25 · Skip AMD','2022','AMD','DD','2025'],
 ['2022–25 · January while saving','2022','none','JD','2025'],
 ['2022–25 · January while spending','2022','none','DJ','2025']]
 const out=id('tests')
 out.replaceChildren()
 for(const [label,first,roster,clock,last] of choices){
  const btn=node('button','','compareRow')
  btn.type='button'
  const key=[first,roster,costs,clock,last].join('/')
  const r=dataset.r[key]
  for(const [v,h] of [[label,''],[r.count+'/'+r.n,'Bills'],[usd(r.before),'Before'],[usd(r.end),'After'],[change(r.delta),'Change']]){
   const part=node('span',v,h==='Change'?(r.delta>=0?'mint':'gold'):'')
   part.dataset.label=h
   btn.append(part)
  }
  btn.setAttribute('aria-pressed',String(key===selection))
  btn.setAttribute('aria-label',label+', '+r.count+' of '+r.n+' paid, before '+usd(r.before)+', after '+usd(r.end)+', savings change '+change(r.delta))
  btn.addEventListener('click',()=>{
   jump(key)
   id('result').setAttribute('tabindex','-1')
   id('result').focus({preventScroll:true})
   id('term').scrollIntoView({block:'start'})
  })
  out.append(btn)
 }
}
function render(){
 const [first,last]=id('term').value.split('-')
 const canMix=first==='2022'
 const select=id('calendar')
 for(const o of select.options)if(o.value[0]!==o.value[1]){o.hidden=!canMix;o.disabled=!canMix}
 if(!canMix&&select.value[0]!==select.value[1])select.value='DD'
 const clock=select.value
 const stem=[first,id('roster').value,q(),clock].join('/')
 selection=stem+'/'+last
 active=dataset.r[selection]
 const r=active
 rows=dataset.s[stem].slice(r.start,r.start+r.n)
 id('period').max=String(r.n)
 const notes={
  DD:'Sell and buy at the same December close. Set aside up to two payments before each spending year.',
  JJ:'Buy at the end of January after setting aside up to three payments including January’s. Waiting a whole month changes market exposure.',
  DJ:'Buy in December while saving, then at January’s end from 2022. Set aside up to three payments in January.',
  JD:'Wait through January while saving. From 2022 buy at the previous December close and reserve up to two payments.'}
 txt('context',notes[clock]+(id('roster').value==='AMD'?' The 2019 and 2020 AMD positions stay in cash.':''))
 txt('result',r.ok?'Every bill paid. Savings recovered.':r.first?'Some bills went unpaid.':'Every bill paid. Savings fell.')
 txt('status',r.ok?'Passed on these dates':'Goal missed')
 id('status').classList.toggle('warn',!r.ok)
 id('status').closest('section').classList.toggle('caution',!r.ok)
 txt('saved',usd(r.before))
 txt('spent',usd(r.paid))
 txt('bills',r.count+' of '+r.n+' payments')
 txt('balance',usd(r.end))
 txt('when','End of '+last)
 txt('duration','After '+(r.start/12)+' years')
 txt('swing',change(r.delta))
 id('swing').className=r.delta>=0?'mint':'gold'
 txt('difference','After withdrawals')
 txt('risk','The lowest month-end value was '+usd(r.lo)+'. Investments lost money in '+r.loss+' of '+r.n+' spending months. The worst month lost '+usd(Math.abs(r.worst))+'.')
 txt('miss',(r.first?'First miss in '+stamp(r.first)+'. '+usd(400000*r.n-r.paid)+' went unpaid.':'All '+r.n+' months had $4,000 ready by the deadline.')+' Select a month to see the cash available.')
 txt('cashTitle','What was ready to spend in December '+last+'?')
 txt('split',usd(r.liquid,2)+' in cash after the deadline. '+(r.sale||r.claims?'The remaining '+usd(r.pending,2)+' was pending from sales or dividends.':'No sales or dividends were pending.')+' Investment gains over the spending period totaled '+usd(r.growth)+'.')
 calendar()
 inspect(active.n)
 compare()
}
for(const key of ['term','calendar','roster','cost'])id(key).addEventListener('change',render)
id('period').addEventListener('input',()=>inspect(chosen()))
id('reset').addEventListener('click',()=>jump('2022/none/standard/DD/2025'))
new ResizeObserver(graph).observe(id('curve'))
render()
