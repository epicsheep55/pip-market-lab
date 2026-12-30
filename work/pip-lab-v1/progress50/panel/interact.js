'use strict'
const byId=s=>document.getElementById(s)
const data=JSON.parse(byId('facts').textContent)
const esc=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c])
const labels=['Original','Weekly strength','Six-hour rise']
const description=[
 'Use the original signal. Look for a leader in a rising market or a possible rebound in a falling market.',
 'Keep an original pick only if its week still shows a gain after taking out its best hourly move.',
 'Keep an original pick only if its price rose by more than 0.5% over the prior six hours.'
]
let selected=1,fee='0'
const e=(id,t)=>byId(id).innerHTML=t
const put=(id,t)=>byId(id).textContent=t
const usd=x=>'$'+Number(x).toFixed(Math.abs(+x-8)<0.005&&+x!==8?4:2)
const cents=n=>Math.abs(n*100).toFixed(2)+'¢'
const pct=n=>String(+Number(n).toFixed(1))+'%'
const sign=(n,t=8)=>+n>t?'up':+n<t?'down':'idle'
const amount=n=>'<b class="'+sign(n)+'">'+usd(n)+'</b>'
const link=(title,url)=>'<a href="'+esc(url)+'">'+esc(title)+'</a>'
const links=pairs=>pairs.map(([title,url])=>link(title,url)).join('')
function press(key,active){
 document.querySelectorAll('[data-'+key+']').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset[key]===String(active))))
}
function meter(label,frac,tint,lt,rt){
 const w=Math.max(0,Math.min(100,+frac))
 return '<div class="meter"><div class="label"><span>'+esc(label)+'</span><b class="'+tint+'">'+pct(w)+'</b></div><div class="track" role="progressbar" aria-label="'+esc(label)+'" aria-valuemin="0" aria-valuemax="100" aria-valuenow="'+w.toFixed(1)+'"><span class="fill '+tint+'" style="width:'+w+'%"></span></div><div class="foot"><small>'+esc(lt)+'</small><small class="'+tint+'">'+esc(rt)+'</small></div></div>'
}
function draw(m){
 const points=[[data.start,8],...m.plot,[data.end,+m.prices['0'].cash]]
 const x=d=>6+((d-data.start)/(data.end-data.start))*502
 const y=v=>7+((9.02-v)/1.76)*142
 const f=t=>+t.toFixed(2)
 const line=points.map(([t,c],i)=>(i?'H'+f(x(t))+'V'+f(y(+c)):'M'+f(x(t))+' '+f(y(+c)))).join('')
 const fill=line+'V155 H6 Z'
 const end=+m.prices['0'].cash
 const alt=labels[selected]+' from $8 to '+usd(end)+' on completed sales at standard costs.'
 let s='<svg role="img" aria-label="'+esc(alt)+'" viewBox="0 0 520 162" preserveAspectRatio="none"><defs><linearGradient id="glow" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stop-color="#58ecc5" stop-opacity=".28"/><stop offset="100%" stop-color="#58ecc5" stop-opacity=".01"/></linearGradient></defs>'
 for(const v of [7.5,8,8.5,9])s+='<path d="M6 '+f(y(v))+'H508" fill="none" stroke="'+(v===8?'#8a9cb4':'#23313e')+'" stroke-dasharray="'+(v===8?'4 5':'2 6')+'"/>'
 s+='<path fill="url(#glow)" d="'+fill+'"/><path d="'+line+'" fill="none" stroke="#65ecc1" stroke-width="2.2" stroke-linejoin="round" vector-effect="non-scaling-stroke"/><circle cx="508" cy="'+f(y(end))+'" r="4" fill="#8cfdd8" stroke="#111822" stroke-width="1.5"/></svg>'
 e('plot',s)
}
function row(n,v,sub='',c=''){
 return '<div class="row"><div>'+esc(n)+(sub?'<small>'+esc(sub)+'</small>':'')+'</div>'+(c?'<b class="'+c+'">'+esc(v)+'</b>':amount(v))+'</div>'
}
function costs(){
 const a=data.methods[selected].prices[fee]
 const b=[['Final cash',usd(a.cash),sign(a.cash)],['Without best sale',usd(a.no_best),sign(a.no_best)],['Without ZEC trades',usd(a.no_asset),sign(a.no_asset)],['Sales',a.sales,'']]
 e('costLine',b.map(([k,n,c])=>'<div><small>'+esc(k)+'</small><b class="'+c+'">'+esc(n)+'</b></div>').join(''))
 press('fee',fee)
}
function render(){
 const m=data.methods[selected],a=m.prices['0'],p=m.goals.passed
 press('pick',selected)
 put('meaning',description[selected])
 put('cash',usd(a.cash));put('profit','+'+cents(+m.gain));byId('profit').className='up'
 put('months',m.months+' / 16');put('sales',a.sales);put('drop','−'+cents(+a.drawdown));draw(m)
 const bars=[...m.bars,{id:'asset',fill_percent:Math.min(100,+m.gain*100/+m.lostCoin),end_usd:a.no_asset}]
 const title={extra:'Extra $0.0002 per side',winner:'Without the best sale',asset:'Without all ZEC trades'}
 e('bars',bars.map(b=>{
   const extra=+b.end_usd-8
   return meter(title[b.id],b.fill_percent,extra>0?'up':'warm',usd(b.end_usd)+' left',cents(extra)+(extra>0?' above $8':' short'))
 }).join(''))
 put('caution','ZEC earned '+usd(m.lostCoin)+' in this record. All other tokens together lost '+cents(8-a.no_asset)+'. Even refunding every cost on those trades leaves a loss.')
 put('checked',p+' of 4')
 const state={pass:'up',fail:'down',unknown:'idle'}
 e('ribbon',m.goals.checks.map(x=>'<span class="'+state[x.state]+'"></span>').join(''))
 e('checks',m.goals.checks.map((x,i)=>row(
 ['Beat $8 after costs','Add $0.0002 on each side','Remove the largest winner','Repeat on new, executable prices'][i],
 {pass:'Pass',fail:'Fail',unknown:'Unproven'}[x.state],i===0?a.sales+' simulated sales · 100 minimum':i===3?'No verified new sample for this rule':'',state[x.state])).join(''))
 e('counter',row('Earlier year',m.early,'8 Jul 2024 – 24 Jul 2025')+
   row('Restart with $8 on recent dates',m.recent,'1 Aug – 27 Dec 2026 · overlapping history')+
   row('Exclude ZEC from the start',m.reranked.ZEC,'Pick again from the other six coins')+
   row('Hold a small amount of SOL',a.passive,'Same start on 1 Aug 2025'))
 put('counterText','The earlier year lost money. Removing ZEC before choosing changes which other trades happen. These are different tests.')
 costs()
}
function work(){
 e('queue',data.queue.map((a,i)=>{
 const status={failed:'Unmet',blocked:'Waiting for prices',passed:'Met in simulation'}[a.state]
 const frac=100*a.done/a.total
 const subtitle=['Price the exact quantity','Test all seven exclusions','Repeat in another year','Check four price settings','Confirm both original hurdles'][i]
 return '<article class="card step"><span class="no">0'+(i+1)+'</span><div><p class="eyeline">'+esc(data.teams[a.team].title)+' &nbsp; / &nbsp; '+esc(status)+'</p><h3>'+esc(subtitle)+'</h3>'+meter(a.done+' of '+a.total+' '+a.unit,frac,a.state==='passed'?'up':a.state==='blocked'?'idle':'warm','','')+'<p>'+esc(a.result)+'</p><p><b>Check</b> &nbsp;'+esc(a.test)+'</p><p><b>Instruction</b> &nbsp;'+esc(a.instruction)+'</p><div class="links">'+link('Evidence',a.file)+(a.followup?link('Follow-up',a.followup):'')+'</div></div></article>'
 }).join(''))
 e('group',Object.entries(data.teams).map(([id,t])=>'<button data-team="'+id+'" aria-pressed="false">'+esc(t.title)+'</button>').join(''))
 team('evidence')
}
function team(id){
 const v=data.teams[id]
 press('team',id)
 e('teamTop','<div class="teamHead"><h2>'+esc(v.task)+'</h2><p>10 of 10 assignments delivered · Lead '+esc(v.title)+'</p><div class="links">'+links(v.links)+'</div></div>')
 e('people',v.people.map((p,i)=>{
  const audited=100*p.done/p.total
  return '<details data-owner="'+esc(id+'/'+p.id)+'"><summary><span class="index">'+String(i+1).padStart(2,'0')+'</span><span>'+esc(p.title)+'</span><b>'+pct(audited)+'</b></summary><div class="details">'+
   meter(p.done.toLocaleString('en-US')+' of '+p.total.toLocaleString('en-US')+' '+p.unit,audited,'up','','Work checked')+
   [['Task',p.step],['Measure',p.measure],['Finding',p.result],['Caution',p.challenge],['Proposed at the time',p.next]].map(([k,t])=>'<p><b>'+k+'</b> &nbsp;'+esc(t)+'</p>').join('')+
   link('Open the work record',p.file)+'</div></details>'
 }).join(''))
}
function list(){
 const group=byId('which').value,key=byId('order').value
 const selected=data.results.filter(x=>group==='all'||x.team===group).sort((a,b)=>(+b[key]-a[key])||a.title.localeCompare(b.title))
 e('roster',selected.map(x=>'<tr><td>'+esc(x.title)+'<small>'+esc(data.teams[x.team]?.title||'Reference')+(x.rule==='costs/range_room'?' · Set aside':'')+(x.rule==='robustness/peer_drop'?' · Rounding concern':'')+'</small></td><td>'+x.sales+'</td>'+['cash','extra','no_best','no_asset','recent'].map(k=>'<td class="'+(key===k?'active ':'')+sign(x[k])+'">'+usd(x[k])+'</td>').join('')+'</tr>').join(''))
}
function showPanel(v){
 press('panel',v)
 for(const id of ['monitor','next','teams','rules'])byId(id).hidden=id!==v
}
document.addEventListener('click',ev=>{
 const b=ev.target.closest('button')
 if(!b)return
 const v=b.dataset
 if(v.panel)showPanel(v.panel)
 if('pick'in v){selected=+v.pick;render()}
 if('fee'in v){fee=v.fee;costs()}
 if(v.team)team(v.team)
 if(b.id==='about'){
  byId('help').hidden=!byId('help').hidden
  b.setAttribute('aria-expanded',String(!byId('help').hidden))
 }
})
for(const k of ['which','order'])byId(k).addEventListener('change',list)
e('refs',links(data.sources))
render();work();list()
