'use strict'
const grab=id=>document.getElementById(id)
const data=JSON.parse(grab('data').textContent)
const field=id=>grab(id).value
const n=id=>Number(field(id))
const count=x=>x.toLocaleString('en-US')
const usd=(x,p=6)=>x===null?'Unknown':(x<0?'−':'')+'$'+(Math.abs(x)/1e6).toFixed(p)
const signed=(x,p=6)=>(x>0?'+':'')+usd(x,p)
const tone=x=>x>0?'gain':x<0?'loss':'soft'
const money=(x,p=6)=>'<span class="'+tone(x)+'">'+signed(x,p)+'</span>'
const tstamp=s=>Math.floor(s/60)+'m '+String(s%60).padStart(2,'0')+'s'
const stat=(label,value,cls='')=>'<div class="stat"><b class="'+cls+'">'+value+'</b><span>'+label+'</span></div>'
const stats=(...rows)=>'<div class="numbers">'+rows.map(r=>stat(...r)).join('')+'</div>'
const line=(title,flag,cls)=>'<div class="line"><div class="cap">'+title+'</div><span class="status '+cls+'">'+flag+'</span></div>'
const rail=(blocks,base)=>'<div class="rail" aria-hidden="true">'+blocks.map(([kind,w])=>'<i class="'+kind+'" style="width:'+100*w/base+'%"></i>').join('')+'</div>'
const box=(title,body,extra='')=>'<div class="card '+extra+'">'+(title?'<h3>'+title+'</h3>':'')+body+'</div>'
const list=items=>'<dl>'+items.map(([a,b])=>'<div><dt>'+a+'</dt><dd>'+b+'</dd></div>').join('')+'</dl>'
const pair=(a,b)=>'<div class="pair">'+a+b+'</div>'
const para=x=>'<p class="desc">'+x+'</p>'
const caution=x=>'<div class="notes">'+x+'</div>'
const split=(principal,locked,fees,limit,cap=1050000)=>{
 const items=[['principal',principal,'Tokens'],['held',locked,'Deposits'],['fee',fees,'Network']]
 return '<div class="meter">'+rail(items,cap)+'<span class="mark" style="left:'+limit*100/cap+'%"><b>'+usd(limit,2)+' limit</b></span></div><div class="meta">'+items.map(([k,v,l])=>'<span><i class="dot '+k+'"></i>'+l+' '+usd(v,v%1?7:6)+'</span>').join('')+'</div>'
}
function assert(ok){ if(!ok)throw Error('Inconsistent research data') }
function exactly(rows,fn){const matched=rows.filter(fn);assert(matched.length===1);return matched[0]}
function pool(){
 const b=data.periods[field('period')],t=n('ticket'),a=field('setup'),g=field('fees'),schedule=field('date')
 const lookup=k=>exactly(b[k],row=>row.input===t&&row.case===g&&row.accounts===a)
 const october=lookup('october'),december=lookup('december'),s=lookup(schedule),q=s.single,c=s.coverage
 const cost=q.reserve-t-q.locked,cap=800000,yes=q.budget,ending=q.result,chg=cap-q.reserve
 const badge=yes?'Fits example limit':'Over limit'
 const title=ending==='capacity'?'The setup costs too much.':ending==='unpriced'?'No sale price was recorded.':'A sale price was available.'
 const context=ending==='capacity'?'The purchase would need '+usd(-chg)+' more than the test allows. No sale is credited.':
 ending==='unpriced'?'The chosen pool had a usable purchase price. No matching reference appeared in its planned sale minute.':'The sale estimate uses all tokens from the example purchase, roughly 15 minutes later. It assumes a fixed time to sell.'
 const reserve=(b.prices[0]*5050000/1e9)
 const head=box('',line((field('period')==='late'?'Late':'Early')+' pool · '+(schedule==='october'?'October':'December')+' deposits',badge,yes?'blue':'warn')+'<h2>'+title+'</h2><p>'+context+'</p>'+
   stats(['Total reserved',usd(q.reserve,4)],['Example limit','$0.80'],[yes?'Room left':'Shortfall',usd(Math.abs(chg),4),yes?'blue':'warn'])+
   split(t,q.locked,cost,cap)+
   caution('<b>Entry still blocked.</b> At '+usd(b.prices[0],2)+' per SOL, Pip’s preliminary reserve plus even the 40¢ minimum needs '+usd(400000+reserve)+'. The bar above uses the chosen purchase and estimated setup costs instead.'),'headline')
 const cash=z=>z.result==='priced'?money(z.spendable):z.result==='capacity'?'<span class="warn">Over budget</span>':'<span class="warn">Unknown</span>'
 const extra=q.result==='priced'?list([['Sale after conversion',usd(q.returned)],['Principal',usd(-t)],['Network charges',usd(-q.fees)],['Deposits held',usd(-q.locked)],['Cash change',cash(q)]])+
     para('This calculation assumes the entry happened. Deposits remain in the accounts. No refund is credited.'):
   q.result==='capacity'?para('A blocked entry has no sale result. Compare the two deposit schedules below. Both use the same historical prices.')+(s.hypothetical_if_ignored!=null?caution('Cash change if the limit were ignored would be '+money(s.hypothetical_if_ignored)+'. It is excluded.'):''):
     para('The planned sale minute had no reference for this pool. The return stays unknown. We did not look for a later price.')
 const income=box('A timed sale','<div class="spark">'+cash(q)+'</div><p>Conditional cash change</p>'+extra)
 const out=c.outcomes
 const coverage=box('Across all pools',rail([['finished',c.spendable.gains],['lost',out.priced-c.spendable.gains],['missing',out.unpriced],['blocked',out.capacity],['absent',out.unavailable]],c.opportunities)+
   list([['Pools before selection',count(c.opportunities)],['No usable purchase',count(out.unavailable)],['Over budget at entry',count(out.capacity)],['Missing sale price',count(out.unpriced)],['Both prices usable',count(out.priced)],['Cash gains among those',count(c.spendable.gains)]])+
   para('These counts include the selected pool. Each alternative would use the same $8. Only the activity leader was chosen.'))
 const bottom=box('Same prices, different deposits',list([['October deposits',usd(october.single.locked)],['October cash change',cash(october.single)],['December deposits',usd(december.single.locked)],['December cash change',cash(december.single)]])+
  para('The chosen pool had '+count(b.summary.lead.slots)+' active slots and '+count(b.summary.lead.transactions)+' completed transactions in the first five minutes. The example reserves '+count(g==='stress'?100000:50000)+' lamports for each leg at the starting SOL price. It values the second fee again at the sale price when computing the cash change.'))
 grab('pool-result').innerHTML=head+pair(income,coverage)+bottom
}
function exitPath(){
 const x=exactly(data.stops,r=>r.principal===n('e-ticket')&&r.accounts===field('e-setup')&&r.cadence===n('cadence'))
 const p=x.path,r=p.conditional,open=r.remaining>0,at=p.sales[0],unsold=100*r.remaining/p.size
 const tick=(s)=>'<div class="log"><time>'+tstamp(s.elapsed)+'</time><strong>'+({first:'First partial sale',second:'Second partial sale',hard:'Hard stop'})[s.trigger]+'</strong><span>'+usd(s.credited-s.fee)+' back after fee</span></div>'
 assert(p.sales.reduce((n,z)=>n+z.credited,0)===r.sale_proceeds&&r.sale_proceeds-r.sale_fees-p.basis===r.available_change&&p.sales.reduce((n,z)=>n+z.fee,0)===r.sale_fees)
 const head=box('',line('If the '+String(x.principal/10000)+'¢ entry went through',open?'Partly sold':'Closed at a loss',open?'warn':'loss')+
 '<h2>'+(open?'Some tokens remained.':'The first check triggered a sale.')+'</h2>'+
 '<p>'+(open?'A partial sale returns some cash. The final outcome depends on what happens to the remaining tokens.':'The check came '+at.elapsed+' seconds after purchase. A 15% stop is a trigger. The actual loss can be larger when fees and deposits are included.')+'</p>'+
 stats(['Sell after 15 min',money(x.timed,4)],['Apply the exit rules',open?'Unknown':money(r.closed_change,4),open?'warn':''],['Tokens left',Math.round(unsold)+'%'])+
 caution('The minimum purchase and provisional reserve exceeded 80¢ before entry. Neither path was an eligible purchase.'),'headline')
 const status=box('What the model sold',p.sales.map(tick).join('')+para((p.ticks.length===1?'Pip checked once. ':'Pip checked '+p.ticks.length+' times. ')+(p.counts.net_failed?p.counts.net_failed+' estimates fell short of the required proceeds. ':'')+'The test ended at the planned time or after a complete sale.'))
 const funds=box('Spendable cash',list([['Opening cost',usd(-p.basis)],['Gross sale proceeds',usd(r.sale_proceeds)],['Sale fees',usd(-r.sale_fees)],['Net sale proceeds',usd(r.sale_proceeds-r.sale_fees)],['Cash change',open?usd(r.available_change):money(r.available_change)],['Remaining units',count(r.remaining)],['Closed result',open?'Unknown':money(r.closed_change)]])+para(open?'The cash change omits the value of unsold tokens. It cannot measure a final loss.':'Cash change includes unrecovered deposits. All token units have a modeled sale.'))
 const scene=box('How much was sold?',rail([['finished',p.size-r.remaining],['missing',r.remaining]],p.size)+
   '<div class="line desc"><b class="gain">'+(100-unsold).toFixed(1)+'% sold</b><b class="warn">'+unsold.toFixed(1)+'% remaining</b></div>'+para('Sale estimates use the original token quantity and its remaining units. No prices are filled in beyond the observed sample.'))
 grab('exit-result').innerHTML=head+pair(status,funds)+scene
}
function size(){
 const x=exactly(data.size,row=>{const e=row.example;return e.plan===n('s-ticket')&&e.created===field('s-setup')&&e.measure===Boolean(n('measure'))&&e.width===n('width')&&e.rate===n('rate')})
 const c=x.example,r=x.result,ok=r.state==='possible',margin=r.margin_1e13/1e7
 const gross=r.cost_1e11/1e5,deposits=r.actual_deposit_lamports*.06,raw=r.final_raw,fee=3000
 const u=x=>(x/1e6).toFixed(6)+' USDC'
 const head=box('',line('Necessary cost check',ok?'Further checks needed':'Fails opening stop',ok?'blue':'warn')+
 '<h2>'+(ok?'The numbers leave room.':'A better quote alone cannot help.')+'</h2><p>'+(ok?'The example can reach the next checks. Pip still needs a separate market price and an acceptable quote for selling the tokens immediately.':'After setup, even Pip’s highest allowed estimate would trigger the stop immediately. This combination cannot pass.')+'</p>'+
 stats(['Proposed purchase',usd(c.plan,2)],['Final amount in USDC',(raw/1e6).toFixed(6),'blue'],['Opening cost',usd(gross,gross%1?7:6)])+
 split(r.debit_1e10/1e4,deposits,fee,820000,1000000)+
 caution('<b>Margin above the stop</b> &nbsp;'+signed(margin,9)+'. A zero margin also fails. The cost includes the entry fee. The allowed sale fee is deducted separately from the return.'),'headline')
 const quote=box('How much must come back?',list([['95% requirement',u(r.reverse_95_min_raw)],['Strict stop requirement',u(r.reverse_stop_min_raw)],['Both with the mark limit',ok?u(r.necessary_reverse_raw):'Impossible']])+
   para('At the minimum purchase output, both the independent market value and Pip’s maximum permitted mark must also exceed the stop. The return figures are in USDC.'))
 const plan=box('Why the order can shrink',list([['Provisional reserve','$0.303000'],['Initial asset size',u(r.initial_raw)],['Measured both deposits',r.measured?'Yes':'No'],['New deposits charged',usd(deposits,7)],['Actual size differs from screen',r.changed_from_screen?'Yes':'No']])+
  para(r.measured?'A smaller provisional size allowed a measurement of both possible accounts. Only newly created accounts add to the modeled debit.':'The first reserve sets the available size here. A failed measurement could block the trade.'))
 const notes=box('A necessary check only',para('All 144 examples use assumed settlement prices, sufficient funding, the same $60 SOL price and a 50,000-lamport allowance per leg. Examples cannot predict how often these setups occur. The bridge is a wrapped SOL account. The target holds the purchased token.'))
 grab('size-result').innerHTML=head+pair(quote,plan)+notes
}
const panels={pool,exit:exitPath,size}
function show(){
 const current=Object.hasOwn(panels,location.hash.slice(1))?location.hash.slice(1):'pool'
 for(const [key,fn] of Object.entries(panels)){
  const link=document.querySelector('nav a[href="#'+key+'"]')
  grab(key).hidden=key!==current
  if(key===current){link.setAttribute('aria-current','page');fn()}else link.removeAttribute('aria-current')
 }
 window.scrollTo(0,0)
}
for(const [key,fn] of Object.entries(panels)){
 const picks=Array.from(grab(key).querySelectorAll('select'))
 for(const s of picks)s.addEventListener('change',fn)
 grab(key).querySelector('button').addEventListener('click',()=>{for(const s of picks)s.selectedIndex=0;fn()})
}
window.addEventListener('hashchange',show)
show()
document.documentElement.dataset.ready='yes'
