'use strict'
const d=JSON.parse(document.getElementById("data").textContent),$=id=>document.getElementById(id)
let group='mixed'
const fmt=v=>(Math.abs(v)<50?'0.00':(v<0?'−':'+')+(Math.abs(v)/10000).toFixed(2))+'¢'
const tone=v=>v>0?'gain':v<0?'loss':''
const paint=v=>'<span class="'+tone(v)+'">'+fmt(v)+'</span>'
const count=v=>v.toLocaleString('en-US')
const arr=()=>d[group]
const txt=(k,v)=>$(k).textContent=v
function highlight(){
 const n=+$('date').value
 const row=arr().weeks[n]
 const val=row[$('mode').value]
 const end=row.end.slice(0,10)
 const msg=row.date+' → '+end
 $('date').setAttribute('aria-valuetext',msg)
 $('prev').disabled=n===0;$('next').disabled=n===73
 Array.from($('bars').children).forEach((e,i)=>e.classList.toggle('active',i===n))
 let info=''
 if(row.all===null)info=row.reason
 else info=row.assets.map((a,i)=>a+' '+(row.repeat[i]?($('mode').value==='skip'?'skipped':'repeated'):'new')+' · '+(row.repeat[i]&&$('mode').value==='skip'?'in cash':fmt(row.gain[i]))).join('　 /　 ')
 $('focus').innerHTML='<div class="line"><b>'+msg+'</b><strong>'+(val===null?'Excluded':paint(val))+'</strong></div><p>'+info+'</p>'
}
function draw(){
 const mode=$('mode').value
 const values=arr().weeks.map(r=>r[mode])
 const max=Math.max(...arr().weeks.flatMap(r=>[Math.abs(r.all),Math.abs(r.skip)]))
 $('bars').innerHTML=values.map((v,i)=>{
  const size=v===null?26:Math.abs(v)*48/max
  return '<i class="'+(v===null?'gap':tone(v))+'" title="'+arr().weeks[i].date+' · '+(v===null?'Excluded':fmt(v))+'" style="--h:'+size+'%;--y:'+(v===null?37:v>0?50-size:50)+'%"></i>'
 }).join('')
 Array.from($('bars').children).forEach((e,i)=>e.onclick=()=>{$('date').value=i;highlight()})
 highlight()
}
function render(){
 for(const e of document.querySelectorAll('[data-set]'))e.setAttribute('aria-pressed',String(e.dataset.set===group))
 const v=arr(),a=v.core.all
 txt('names',v.symbols.slice(0,3).join(' · ')+'　 /　 '+v.symbols.slice(3).join(' · '))
 $('tiles').innerHTML=[['Follow both',a.base,a.n+' priced weeks'],['Skip repeats',a.remaining,a.skips+' of '+2*a.n+' picks skipped'],['Skip at random',a.base+a.expected,'Same count each week'],['Skip vs. random',a.excess,'Extra gain or loss']].map(([h,b,f])=>'<div class="tile"><span>'+h+'</span><strong class="'+tone(b)+'">'+fmt(b)+'</strong><small>'+f+'</small></div>').join('')
 $('halves').innerHTML='<table><thead><tr><th>Starts</th><th>Priced</th><th>Follow</th><th>Skip</th></tr></thead><tbody>'+['first','second'].map((k,j)=>{
  const g=v.core[k]
  return '<tr><td>'+(j?'38–74':'1–37')+'</td><td>'+g.n+' / 37</td><td>'+paint(g.base)+'</td><td>'+paint(g.remaining)+'</td></tr>'
 }).join('')+'</tbody></table>'
 txt('coverage',group==='mixed'?'The weekly average turned negative in the second half. All 74 scheduled weeks had usable data.':'We excluded 21 weeks with incomplete rankings and one missing sale price. Only 15 weeks in the second half could be compared.')
 txt('why',group==='mixed'?'ZEC drove the positive average':'Cash did most of the work')
 txt('muted',group==='mixed'?'Replacing every ZEC result with zero changes the weekly average from '+fmt(a.base)+' to '+fmt(v.muted)+'. All other coins and weights stay the same.':'All six coins contributed losses in total. Skipping repeats reduced the loss, but even a random choice of which names to skip was slightly better on average.')
 const c=v.exact.pair
 txt('control','We also kept the number of skips fixed for each pair of winners. '+count(c.at_least)+' of '+count(c.total)+' possible schedules did as well as or better than skipping repeats. This is a historical comparison.')
 txt('sensitivity','Without costs, following winners averaged '+fmt(v.raw)+' per week. At 0.50% per side plus the same fixed charge, that became '+fmt(v.stress)+'. Repeated purchases can make costs decisive.')
 const h=v.exact.pair_half
 txt('schedules','When we also matched within each half, '+count(h.at_least)+' of '+count(h.total)+' schedules tied or beat the repeat rule. These schedules redistribute skips only when one of the two winners repeats.')
 txt('held','Holding all six coins equally from 22 February 2025 through 25 July 2026 averaged '+fmt(v.hold)+' per ticket over the entire period after one round trip. The weekly results above measure one week each. The different horizons make direct comparison misleading.')
 draw()
}
for(const e of document.querySelectorAll('[data-set]'))e.onclick=()=>{group=e.dataset.set;render()}
$('date').oninput=highlight
$('prev').onclick=()=>{$('date').stepDown();highlight()}
$('next').onclick=()=>{$('date').stepUp();highlight()}
$('mode').onchange=draw
render()
