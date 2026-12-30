'use strict'
const $=id=>document.getElementById(id), d=JSON.parse($('data').textContent)
const set=(id,s)=>{$(id).textContent=s}
function value(raw){const [a,b]=String(raw).split('/').map(Number);return a/(b??1)}
function cents(n){
 const x=value(n)/10000
 if(x===0)return '0¢'
 return (x>0?'+':'−')+(Math.abs(x)<.001?'<0.001':Math.abs(x).toFixed(3))+'¢'
}
function money(c){return '$'+(c/100).toFixed(2)}
function tint(x){return value(x)>0?'gain':value(x)<0?'loss':''}
function tag(t,s,cls=''){const n=document.createElement(t);n.className=cls;n.textContent=s;return n}
function put(id,name,out,diff=false){
 const row=tag('div','','flow')
 row.append(tag('span',name),tag('b',diff?cents(out):out,diff?tint(out):''))
 $(id).append(row)
}
function time(epoch){return new Date((epoch+7200)*1000).toISOString().slice(11,16)}
const timeline=d.scheduled.map(time)
const title={priced:'Priced',stopped:'Stopped',unknown:'Gap',skipped:'No debit'}
const why={'previous gap':'An earlier price was missing. No later activity was assumed.',
 'no opening mark':'No reliable opening SOL price.','no closing mark':'No reliable closing SOL price.',
 'off schedule':'The public clock was outside the scheduled interval.',
 'unmatched readings':'The observation times did not match.','out of order':'The banks were out of order.',
 'full reserve':'The smallest purchase plus the full network reserve exceeded the cap.',
 'below minimum':'The amount left after costs was below the minimum.',
 'ten percent':'The full opening debit would exceed the 10% cap.',
 'not enough USDC':'There was too little USDC.','exit reserve':'The required SOL reserve would be short.',
 'unpriced purchase':'Available pool data could not price the full purchase.',
 'unpriced sale':'Available pool data could not price the full sale.',
 'unpriced time':'A matched sale time was unavailable.'}
let k=d.marks.length-1
if(d.through===9){
 const n=d.carry.resolved,m=d.carry.paths.filter(p=>p.final&&value(p.final.relative)>0).length
 set('answer',n?m+' of '+n+' fully observed examples finished ahead of sitting still.':'No path could be measured for the full period.')
 set('sample',(12-n)+' of 12 full-period comparisons unresolved')
}else{
 set('answer','The full-period result needs all seven readings.')
 set('sample',d.marks.length+' of 7 intervals released')
}
const clock=timeline.map((t,i)=>{
 const b=tag('button',t);b.append(tag('small',''))
 b.disabled=i>=d.marks.length
 b.onclick=()=>{k=i;draw()}
 $('clock').append(b)
 return b
})
const buttons=[]
for(const token of ['JUP','RAY','PYTH'])for(const opt of ['direct','bridge']){
 const b=tag('button','')
 b.append(tag('span',token+' · '+(opt==='direct'?'Direct':'Via SOL')),tag('b',''))
 b.onclick=()=>{$('token').value=token;$('path').value=opt;draw()}
 $('map').append(b)
 buttons.push(b)
}
function draw(){
 const carry=$('scope').value==='carry'
 const paths=d[$('scope').value].paths.filter(p=>p.option===$('setup').value)
 const path=paths.find(p=>p.asset===$('token').value&&p.style===$('path').value)
 const r=path.rows[k],x=r.delta
 clock.forEach((b,j)=>{
   b.setAttribute('aria-pressed',String(j===k))
   b.querySelector('small').textContent=b.disabled?'Pending':title[path.rows[j].state]
 })
 paths.forEach((p,j)=>{
   const row=p.rows[k],b=buttons[j],num=b.querySelector('b')
   b.setAttribute('aria-pressed',String(p===path))
   num.className=row.delta?tint(row.delta.relative):'minor'
   num.textContent=row.delta?cents(row.delta.relative):title[row.state]
 })
 const uncounted=paths.filter(p=>!p.rows[k].delta).length
 set('coverage',(6-uncounted)+' of 6 available. A gap stops the ongoing calculation. No debit means an opening cost check ruled out a new purchase.')
 set('legend','Select a scheduled start. '+(carry?'Balances carry over, including the SOL price changes between starts.':'Each comparison starts fresh, even after a gap.'))
 const end=time(d.scheduled[k]+1020)
 set('span',path.asset+' · '+timeline[carry?0:k]+' – '+end)
 set('state',title[r.state]+' at '+timeline[k])
 $('detail').hidden=!x
 $('flows').replaceChildren()
 $('display').replaceChildren()
 for(const id of ['idle','relative','change']){
  const el=$(id)
  el.className=x?tint(x[id]):''
  el.textContent=x?cents(x[id]):'—'
 }
 if(!x){
   set('cent','Unresolved')
   set('note','')
   set('rounded','')
   const s=path.rows.find(i=>i.state==='unknown')
   const line=r.state==='stopped'?' First gap at '+timeline[s.index-3]+'. '+why[s.why]:''
   set('explain',why[r.why]+line+' No return is assigned.')
   return
 }
 const compare=value(x.relative)
 const b=r.balance
 let result=!b.rounds?'No purchase has gone through in this example.':compare>0?'Trading left more available than doing nothing.':compare<0?'Trading left less available than doing nothing.':'Trading made no difference to available value.'
 if(r.state==='skipped')result=why[r.why]+' '+result
 if(x.sign_difference)result+=' The balance movement alone gives a different impression.'
 set('explain',result)
 set('cent',b.rounds+' modeled round trip'+(b.rounds===1?'':'s')+' · after costs')
 put('flows','USDC received minus spent',x.gross,true)
 put('flows','Network fees',-value(x.fees),true)
 put('flows','SOL set aside',-value(x.deposit),true)
 put('flows','Trade effect',x.relative,true)
 set('note',b.tied?'If all set-aside SOL were also valued, the difference would be '+cents(x.credited)+'. Its return is unverified.':'No new deposit is charged in this calculation.')
 put('display','At the start',money(x.first_cents))
 put('display','Left alone',money(r.end_cents))
 put('display','After modeled activity',money(x.last_cents))
 put('display','Apparent change',(x.display_change>0?'+':'')+x.display_change+'¢')
 const lead=x.display_differs?'At two decimals the apparent change hides a smaller movement. ':''
 set('rounded',lead+'The three balances above round to the nearest cent. Actual modeled changes use full precision.')
}
for(const k of ['scope','token','path','setup'])$(k).onchange=draw
draw()
