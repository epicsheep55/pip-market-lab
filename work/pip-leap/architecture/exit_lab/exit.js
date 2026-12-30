'use strict'
const el=id=>document.getElementById(id)
const data=JSON.parse(el('data').textContent)
const node=(kind,value,cls)=>{const box=document.createElement(kind);if(value!=null)box.textContent=value;if(cls)box.className=cls;return box}
const show=(id,value)=>el(id).textContent=value
const qty=(n,a,b=a+'s')=>n+' '+(n===1?a:b)
function cents(z,sign=true,dp=2){
 if(z==null)return '—'
 return (z<0?'−':z>0&&sign?'+':'')+Math.abs(z*100).toFixed(dp)+'¢'
}
const tone=z=>z>0?'up':z<0?'down':''
const reading=t=>new Date(t*1000).toLocaleString('en-GB',{timeZone:'UTC',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',hourCycle:'h23'})
const names={original:'15 minutes',longer:'60 minutes',mark:'Price stop',staged:'Staged exits'}
const endings={time:'Time limit',hard:'Hard stop',trail:'Trailing stop',first:'First target',second:'Second target'}
const where={open:'at the open',close:'at the close',low:'at the low'}
if(data.through==='b')el('block').add(new Option('Both periods','both'))
el('block').add(new Option('A · First period','a'))
if(data.through==='b')el('block').add(new Option('B · Second period','b'))
let entries=[]
function detail(){
 const box=el('detail'),entry=entries[Number(el('entry').value)]
 box.replaceChildren()
 if(!entry)return
 const sale=entry[el('stress').value]
 const q=entry.entry
 const debit=q.amount_in/1e6,hold=q.locked*61.29/1e9,fee=50000*61.29/1e9
 box.append(node('p',q.asset+' · '+cents(debit,false,4)+' for tokens, '+cents(hold,false,4)+' tied up in storage and '+cents(fee,false,4)+' in modeled entry fees.'))
 const pair=node('div',null,'columns')
 for(const k of ['original','staged']){
  const r=sale.results[k]
  const c=node('article')
  const net=r.net/1e11
  c.append(node('h3',names[k]),node('p',cents(net,true,4),'money '+tone(net)))
  const ol=node('ul')
  for(const item of r.sales){
   const text=endings[item.action]+' · '+item.shares*25+'% of the original position. '+cents(item.usd/1e6,false,4)+' before the exit fee, '+where[item.where]+' of the '+reading(q.start+item.bar*300)+' UTC bar.'
   ol.append(node('li',text))
  }
  c.append(ol,node('p',qty(r.sales.length,'sale')+' · '+cents(r.sales.length*fee,false,4)+' in exit fees.'))
  pair.append(c)
 }
 box.append(pair)
 const ceiling=sale.ideal/1e11
 box.append(node('p','With perfect timing and a buyer at the hour’s high, the modeled change after costs would be '+cents(ceiling)+'.','sub'))
}
function draw(){
 const condition=r=>r.rule===el('rule').value&&r.existing===(el('rent').value==='existing')
 const part=el('block').value
 const g=data.summary.find(r=>condition(r)&&r.part===part)
 const p=g[el('stress').value]
 const n=g.common,t=p.staged
 entries=data.records.filter(r=>condition(r)&&(part==='both'||r.part===part)&&r.status==='ready')
 const m=(g.status.missing||0)
 show('coverage',qty(n,'comparable purchase')+' out of '+g.original+' completed · '+(g.status.late||0)+' too close to the end · '+m+' missing a price'+(g.unresolved?' · An original purchase was unresolved':''))
 el('steps').replaceChildren()
 el('entry').replaceChildren()
 el('terminal').replaceChildren()
 el('ledger').hidden=!n
 for(const id of ['peak','deposit','requests','outcome','caution'])show(id,'')
 if(!n){
  show('question','No comparable purchase')
  show('outcome',g.original?'No completed purchase had a full hour of prices within the selected period.':'The starting rule produced no completed purchase here. The comparison has no return to measure.')
  show('ideal','No measurable price range')
  show('sold','No staged sale to inspect')
  detail()
  return
 }
 const diff=p.total.mean
 const text=diff===0?'Both methods finished level.':diff>0?'Staged exits improved the average by '+cents(diff,false)+'.':'Staged exits cost an extra '+cents(-diff,false)+' per entry.'
 show('question',text)
 const status=t.mean<0?'The staged method lost money on average.':t.mean===0?'This average matched cash.':'The staged average was positive in this sample.'
 show('outcome',status+' '+(p.total.excluding_best==null?'Only one comparison was available.':'Excluding the best comparison leaves an average difference of '+cents(p.total.excluding_best)+'.'))
 const span=Math.max(0.000001,...Object.keys(names).map(k=>Math.abs(p[k].mean)))
 for(const [key,label]of Object.entries(names)){
  const r=p[key],val=r.mean,line=node('div',null,'measure')
  line.dataset.method=key
  const track=node('div',null,'track')
  track.setAttribute('aria-hidden','true')
  const bar=node('span',null,tone(val))
  bar.style.width=(50*Math.abs(val)/span)+'%'
  bar.style[val<0?'right':'left']='50%'
  track.append(bar)
  line.append(node('b',label),track,node('strong',cents(val),tone(val)),node('small',r.wins+' / '+n+' positive'))
  el('steps').append(line)
 }
 show('caution','Change one thing at a time. Waiting longer changed the average by '+cents(p.wait.mean)+', using the displayed price for stops by '+cents(p.basis.mean)+' and splitting sales by '+cents(p.part.mean)+'. Results can overlap and cannot be added into a portfolio.')
 show('ideal',p.ideal.wins+' of '+n+' could beat cash at the high')
 show('peak','Selling at the hour’s high would still leave '+(n-p.ideal.wins)+' of '+n+' purchases at or below break-even. We only know that high in hindsight.')
 show('deposit',g.existing?'These purchases assume all necessary accounts already existed.':'Excluding deposits alone, '+p.ideal_without_storage.wins+' of '+n+' could have beaten cash at the high. We never assume the deposit returns to the spendable balance.')
 show('sold',t.first+' reached the first paid target')
 for(const k of ['hard','trail','time']){
  const item=node('div')
  item.append(node('b',t.ends[k]||0),node('span',endings[k]))
  el('terminal').append(item)
 }
 show('requests',qty(t.requested,'profit check')+' at the next open. '+t.refused+' failed the price or cost test. '+t.second+' second targets filled in the model. A stop can come first.')
 entries.forEach((r,i)=>el('entry').add(new Option(reading(r.entry.start)+' · '+r.entry.asset,String(i))))
 detail()
}
for(const key of ['rule','block','rent','stress'])el(key).addEventListener('change',draw)
el('entry').addEventListener('change',detail)
draw()
