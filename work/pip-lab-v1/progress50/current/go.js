'use strict'
const $=id=>document.getElementById(id), all=q=>Array.from(document.querySelectorAll(q))
const D=JSON.parse($('facts').textContent), dates=['early','later','recent']
const variants=['plurality','weekly','original','confirmed','impulse','size','rotate','both']
let name='plurality',period='later',fee='0',points=[],cx=[],cy=[],current=null
const short=n=>n==='plurality'?'Combined vote':D.methods[n].label
const money=n=>'$'+Number(n).toFixed(Math.abs(n-8)>0&&Math.abs(n-8)<.005?4:2)
const raw=n=>'$'+Number(n).toFixed(4)
const delta=n=>(n>0?'+':n<0?'−':'')+(Math.abs(n)<.1?(100*Math.abs(n)).toFixed(2)+'¢':money(Math.abs(n)))
const tone=n=>n>0?'up':n<0?'down':'flat'
const above=n=>Number(n)>8?'over $8':Number(n)<8?'short':'at cash'
function el(t,text='',style=''){let q=document.createElement(t);if(text!=='')q.textContent=text;if(style)q.className=style;return q}
function part(where,label,value,style=''){
 const div=el('div',label)
 div.append(el('b',value,style))
 where.append(div)
}
function row2(where,a,b,style='',css='line topline'){
 const q=el('div','',css);q.append(el('span',a),el('strong',b,style));where.append(q)
}
function chooseView(key){
 for(const q of all('[data-view]')){
  const yes=q.dataset.view===key
  q.setAttribute('aria-pressed',String(yes))
  $(q.dataset.view).hidden=!yes
 }
}
function mark(list,prop,active){for(const b of all(list))b.setAttribute('aria-pressed',String(b.dataset[prop]===active))}
function dateKey(t){
 return new Date(1000*t).toLocaleString('en-GB',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'})
}
function updatePoint(i){
 current=i
 const [t,coin,net,amount]=points[i],c=$('cursor')
 c.value=i
 const pos='translate('+cx[i]+' '+cy[i]+')'
 $('point').setAttribute('transform',pos)
 $('rule').setAttribute('x1',cx[i])
 $('rule').setAttribute('x2',cx[i])
 const text=i===0?'Initial cash':coin+'  ·  '+delta(net)
 const sale=i===0?'Start':i+' / '+(points.length-1)
 c.setAttribute('aria-valuetext',sale+' · '+dateKey(t)+' · '+text+' · '+raw(amount))
 $('record').replaceChildren(el('span',dateKey(t)),el('b',text,tone(net)),el('span',sale),el('b',raw(amount)))
}
function chart(data){
 const [,start,end]=D.dates[period]
 const [from,until]=D.bounds[period]
 const nums=data.plot.map(r=>[r[0],r[1],Number(r[2]),Number(r[3])])
 points=[[from,'',0,8],...nums]
 const balances=points.map(r=>r[3])
 const low=Math.min(...balances),high=Math.max(...balances)
 const x=t=>4+512*(t-from)/(until-from),y=a=>167-(a-low)*156/Math.max(.00001,high-low)
 cx=points.map(r=>x(r[0]));cy=points.map(r=>y(r[3]))
 const line='M4 '+cy[0]+cy.slice(1).map((z,i)=>'H'+cx[i+1]+'V'+z).join('')+'H516'
 const base=y(8)
 const shade=data.cash>8?'#64e9c0':'#ff9996'
 $('chart').innerHTML='<defs><linearGradient id="fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="'+shade+'" stop-opacity=".25"/><stop offset="1" stop-color="'+shade+'" stop-opacity="0"/></linearGradient></defs>'+
 [12,51,90,129,168].map(v=>'<path d="M4 '+v+'H516" stroke="#293646" stroke-dasharray="2 5"/>').join('')+
 '<path d="'+line+'V178H4Z" fill="url(#fill)"/><path d="M3 '+base+'H517" fill="none" stroke="#adbfd3" stroke-dasharray="6 5"/>'+
 '<path d="'+line+'" stroke="'+shade+'" stroke-width="2" fill="none" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>'+
 '<line id="rule" y1="0" y2="178" stroke="#8296ad" stroke-dasharray="2 4"/><circle id="point" r="4.4" fill="'+shade+'" stroke="#142334" stroke-width="1.7"/>'
 $('chart').setAttribute('aria-label',data.trades+' simulated sales from '+start+' to '+end+'. Closed cash ranged from '+raw(low)+' to '+raw(high)+'.')
 $('cursor').max=points.length-1
 $('start').textContent=start;$('end').textContent=end
 $('extent').textContent=money(low)+' – '+money(high)
 document.querySelector('.key').style.setProperty('--mint',shade)
 updatePoint(points.length-1)
}
function trace(e){
 const box=$('cursor').getBoundingClientRect()
 const x=520*(e.clientX-box.left)/box.width
 let i=0
 while(i+1<cx.length&&x>=(cx[i+1]+cx[i])/2)i++
 if(i!==current)updatePoint(i)
}
$('cursor').addEventListener('input',e=>updatePoint(Number(e.target.value)))
$('cursor').addEventListener('pointermove',trace)
$('cursor').addEventListener('pointerup',trace)
$('cursor').addEventListener('pointerleave',e=>{if(e.pointerType==='mouse'&&document.activeElement!==$('cursor'))updatePoint(points.length-1)})
$('cursor').addEventListener('blur',()=>updatePoint(points.length-1))
function pressure(label,percent,after){
 const p=el('div','','press'),ok=Number(after)>8
 const style=ok?'up':percent>0?'warn':'down'
 row2(p,label,Number(percent).toFixed(Number(percent)%1?1:0)+'%',style)
 const track=el('div','','track'),bar=el('div','',style)
 bar.style.width=percent+'%';track.append(bar)
 Object.entries({role:'progressbar','aria-label':label+' · share of setback covered','aria-valuemin':'0','aria-valuemax':'100','aria-valuenow':percent}).forEach(([k,v])=>track.setAttribute(k,v))
 p.append(track)
 const gap=Number(after)-8,caption=gap===0?'Break-even':(100*Math.abs(gap)).toFixed(2)+'¢ '+above(after)
 row2(p,raw(after)+' left',caption,tone(gap),'line below')
 $('pressures').append(p)
}
function stress(){
 mark('[data-fee]','fee',fee)
 const t=D.methods[name][period].settings[fee]
 const s=$('stress');s.replaceChildren()
 for(const [title,key] of [['After all sales','cash'],['Without best sale','best'],['Without top coin','asset'],['Small SOL hold','passive']])part(s,title,raw(t[key]),tone(t[key]-8))
 part(s,'Sales',String(t.trades))
}
function refresh(){
 const selected=D.methods[name],c=selected[period],b=c.settings['0']
 $('desc').textContent=selected.how
 $('pick').value=name
 for(const p of dates){
   const [label,start,end]=D.dates[p],x=selected[p].settings['0'].cash
   const btn=$('p-'+p)
   btn.replaceChildren(el('strong',label),el('b',money(x)),el('small',start+' – '+end),el('span',delta(x-8),'delta '+tone(x-8)))
   btn.setAttribute('aria-label',label+' from '+start+' to '+end+' · '+raw(x))
 }
 mark('[data-period]','period',period)
 $('cash').textContent=money(b.cash)
 $('gain').className=tone(b.cash-8);$('gain').textContent=delta(b.cash-8)
 $('sales').textContent=b.trades
 $('months').textContent=b.months+' / '+b.allMonths
 $('cost').textContent=money(b.fees)
 $('when').textContent=period==='early'?'Binance prices':'KuCoin prices'
 chart(b)
 $('pressures').replaceChildren()
 pressure('Extra $0.0002 per side',c.covers[0],c.settings['200'].cash)
 pressure('Without the best sale',c.covers[1],b.best)
 pressure('Without '+(b.top?b.top+' trades':'the top coin'),c.covers[2],b.asset)
 let note
 if(!b.top)note='No coin had a positive total across its trades.'
 else note=b.top+' contributed '+raw(b.contribution)+'. The other trades together '+(b.asset>8?'earned ':b.asset<8?'lost ':'broke even')+(b.asset!=8?raw(Math.abs(b.asset-8)):'')+'.'
 $('dependency').textContent=(b.cash<=8?'No base gain to absorb a loss. ':'')+note
 $('score').replaceChildren(el('span','Checks passed'),el('strong',c.passes+' / 4 · '+c.passes*25+'%'))
 document.querySelector('.scoretrack').setAttribute('aria-valuenow',c.passes*25)
 document.querySelector('.scoretrack div').style.width=c.passes*25+'%'
 stress();comparison()
}
function change(name0,p){
 name=name0;period=p;fee='0'
 refresh()
}
function comparison(){
 const tbl=$('table');tbl.replaceChildren()
 const head=el('div','','compareline head')
 for(const t of ['Method','Earlier','Later','Restart'])head.append(el('span',t))
 tbl.append(head)
 for(const n of [...variants,'sol']){
    const row=el('div','','compareline'+(name===n?' selected':''))
    const button=el(n==='sol'?'span':'button',n==='sol'?'Hold SOL':short(n))
    if(n!=='sol'){
      button.dataset.select=n
      button.addEventListener('click',()=>{
         change(n,period);chooseView('main');$('pick').focus();document.querySelector('nav').scrollIntoView()
      })
    }
    row.append(button)
    for(const p of dates){
       const a=D.methods[n==='sol'?'weekly':n][p].settings['0']
       const x=a[n==='sol'?'passive':'cash']
       const result=el('span',money(x),tone(x-8));result.title=raw(x)
       row.append(result)
    }
    tbl.append(row)
 }
}
function teamWork(){
 const names={evidence:'Evidence',costs:'Costs',robustness:'Dependence',execution:'Execution',ideas:'New ideas'}
 const docs={execution:'See the price rehearsal',costs:'Trace the costs',robustness:'Check the coin test',ideas:'Compare periods',evidence:'Check the numbers'}
 const roles={exact_units:'Exact quantity reviewer',efficiency:'Cost analyst',ideas:'New ideas lead',concentration:'Concentration reviewer',evidence50:'Evidence lead'}
 for(const [i,item] of D.queue.entries()){
    const details=el('details'),s=el('summary'),list=el('dl')
    s.append(el('span','0'+(i+1),'number'),el('span',names[item.team],'tname'),el('span',item.question,'question'))
    const stage=D.criteria[item.team]
    const ratio=Math.round(stage.done/stage.total*1000)/10
    const summary=el('span',stage.done+' / '+stage.total+' · '+ratio+'%','metric '+(stage.done===stage.total?'up':stage.done?'warn':'muted'))
    const track=el('span','','track'),fill=el('span')
    fill.style.width=ratio+'%';track.append(fill);summary.append(track);s.append(summary)
    summary.setAttribute('aria-label',stage.done+' out of '+stage.total+' '+stage.unit+' met the test')
    for(const [a,b] of [['Assigned to',roles[item.owner]],['Evidence test',stage.test],['Prior result',stage.result],['Start condition',item.trigger],['Check',item.action],['When to stop',item.stop],['Why',item.why]]){
        list.append(el('dt',a),el('dd',b))
    }
    const a=el('a',docs[item.team]);a.href=D.links[item.team]
    details.append(s,list,a)
    $('dispatch').append(details)
 }
}
for(const n of variants){const opt=el('option',short(n));opt.value=n;$('pick').append(opt)}
for(const p of dates){
 const b=el('button')
 b.id='p-'+p;b.dataset.period=p;b.addEventListener('click',()=>change(name,p));$('periods').append(b)
}
for(const q of all('[data-doc]'))q.href=D.links[q.dataset.doc]
for(const q of all('[data-view]'))q.addEventListener('click',()=>chooseView(q.dataset.view))
for(const q of all('[data-fee]'))q.addEventListener('click',()=>{fee=q.dataset.fee;stress()})
$('why').addEventListener('click',()=>{
 $('help').hidden=!$('help').hidden;$('why').setAttribute('aria-expanded',String(!$('help').hidden))
})
$('pick').addEventListener('change',e=>change(e.target.value,period))
teamWork();refresh()
