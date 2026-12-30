'use strict'
const $=q=>document.querySelector(q)
const $a=q=>Array.from(document.querySelectorAll(q))
const fmt=(v)=>v.toLocaleString('en-US')
const sign=v=>v>0?'+':v<0?'−':''
const money=v=>sign(v)+Math.abs(v).toFixed(2)+'¢'
const tone=v=>v>0?'gain':v<0?'loss':'neutral'
const col=v=>'<span class="'+tone(v)+'">'+money(v)+'</span>'
const tile=(label,metric,foot)=>'<div class="tile"><span>'+label+'</span><strong>'+metric+'</strong><small>'+foot+'</small></div>'
const active=(list,fn)=>list.forEach((e,i)=>e.setAttribute('aria-pressed',fn(e,i)))
const brief=t=>new Date(t+'T00:00:00Z').toLocaleDateString('en-GB',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'})
let group='mixed',mode='primary',item=0
const fee={
 primary:'First trade · Two deposits stay locked. Variable cost is 0.2% each way, plus two fixed charges.',
 raw:'No costs · Same entry dates. Stops use raw prices. Fixed charges and locked deposits are both zero.',
 par:'Deposits returned · Refund the two deposits in the final calculation only. Exit timing stays the same as the first trade model.',
 stress:'Higher fees · 0.5% each way, plus fixed charges and two locked deposits.',
 forward:'Quote stress · An illustrative 3.20% round-trip cost replaces the two variable charges. Fixed charges and deposits stay in the calculation.'
}
const plans={cash:'Stay in cash',candidate:'Buy after the drop',immediate:'Buy on day one',uniform:'Wait at random',exposed:'Wait in active periods'}
function draw(){
 const g=d[group],c=g.costs[mode],{avg,stats}=c
 active($a('#choices button'),e=>e.dataset.set===group)
 $('#note').textContent=fee[mode]
 $('#totals').innerHTML=tile('Average result',col(avg.candidate),'Across 108 examples')+
 tile('Times invested',stats.trade+' / 108',(108-stats.trade)+' stayed in cash')+
 tile('Early stops',stats.stop+' / '+stats.trade,stats.positive+' profitable entries')+
 tile('Second half',col(c.late),'First half '+money(c.early))
 $('#grid').innerHTML=g.slots.map((r,i)=>{
   const v=r[mode].gain
   return (i%18?'':'<small>'+r.asset+'</small>')+
   '<button data-i="'+i+'" class="'+tone(v)+'" aria-label="'+r.asset+', '+brief(r.start)+', '+(r.entry?money(v):'cash')+'">'+(r.entry?sign(v)||'=':'·')+'</button>'
 }).join('')
 $('#compare').innerHTML=Object.entries(plans).map(([key,p])=>{
   const x=avg[key],width=Math.abs(x)*5,left=x<0?75-width:75
   return '<div class="line"><span>'+p+'</span><b>'+col(x)+'</b></div><div class="track"><i class="'+tone(x)+'" style="--start:'+left+'%;--extent:'+width+'%"></i></div>'
 }).join('')
 show(item)
}
function show(i,setFocus=false){
 const r=d[group].slots[i]
 if(!r)return
 item=i
 const x=r[mode],cells=$a('#grid button')
 active(cells,(_,k)=>k===i)
 cells.forEach((cell,k)=>cell.tabIndex=i===k?0:-1)
 if(setFocus){
  cells[i].focus({preventScroll:true})
  cells[i].scrollIntoView({block:'nearest',inline:'nearest'})
 }
 let info='<strong>'+r.asset+' · '+(r.entry?col(x.gain):'Stayed in cash')+'</strong><p>'+brief(r.start)+' to '+brief(r.end)+'</p>'
 if(r.entry){
   const drop=(100*(1-r.ratio))
   info+='<p>Modeled buy at '+r.entry+' UTC. '+(drop>=0?drop.toFixed(2)+'% below':(-drop).toFixed(2)+'% above')+' the starting price.'+(r.holds?'':' The price had already moved back above the trigger.')+'</p>'+
    '<p>'+(x.action==='Stop'?'Stop hit during the hour starting ':'Period ended at ')+x.sold+' UTC.</p>'
 }else info+='<p>No daily reading reached the threshold in this period.</p>'
 $('#focus').innerHTML=info
}

$('#choices').onclick=e=>{if(e.target.dataset.set){
 group=e.target.dataset.set;item=0;draw()
}}
$('#price').onchange=e=>{mode=e.target.value;draw()}
$('#grid').onclick=e=>{const v=e.target.dataset.i;if(v!==undefined)show(+v,true)}
$('#grid').onkeydown=e=>{
 const jump=matchMedia('(max-width:620px)').matches?9:18
 const moves={ArrowLeft:-1,ArrowRight:1,ArrowDown:jump,ArrowUp:-jump}
 if(Object.hasOwn(moves,e.key)){e.preventDefault();show(item+moves[e.key],true)}
}
$a('[data-page]').forEach(b=>b.onclick=()=>{
 active($a('[data-page]'),e=>e===b)
 $a('article').forEach(t=>t.hidden=t.id!==b.dataset.page)
})
const terms={attempts:'Inspections',vacancies:'Empty slots',received:'Responses',current:'Current data',hint:'Initial hints',eligible:'Still eligible',supported:'Proof passed',strict:'Strict passes',strict_mints:'Distinct tokens¹',venue_sum:'Total venues²',all_identities:'Markets checked'}
function scan(i){
 const v=i===-1?d.overall:d.worlds[i]
 active($a('#worlds button'),(_,n)=>n===i)
 $('#all').setAttribute('aria-pressed',i===-1)
 $('#wh').textContent=i===-1?'All 2,880 scans':'Scenario '+i+' · 120 scans'
 $('#s tbody').innerHTML=Object.entries(terms).map(([k,name])=>{
  const b=v.base[k],p=v.preview[k],x=p-b
  return '<tr><td>'+name+'</td><td>'+fmt(b)+'</td><td>'+fmt(p)+'</td><td>'+sign(x)+Math.abs(x)+'</td></tr>'
 }).join('')
 $('#mix').textContent='¹ Unique tokens with a strict pass. ² Different venues per scan, added over time. Distinct counts reset for each scenario.'
}

$('#worlds').innerHTML=d.worlds.map((w,i)=>{
 const gain=w.preview.strict-w.base.strict,delta=sign(gain)+Math.abs(gain)
 return '<button class="'+tone(gain)+'" aria-label="Scenario '+i+', change '+delta+'"><small>'+String(i).padStart(2,'0')+'</small>'+delta+'</button>'
}).join('')
$a('#worlds button').forEach((b,i)=>b.onclick=()=>scan(i))
$('#all').onclick=()=>scan(-1)
draw()
scan(-1)
