'use strict';
const el=id=>document.getElementById(id),D=JSON.parse(el('dataset').textContent)
const safe=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;')
const num=(v,n=0)=>v.toLocaleString('en-US',{minimumFractionDigits:n,maximumFractionDigits:n})
const signed=(v,n=4)=>v==null?'Unpriced':(v<0?'−':v>0?'+':'')+'$'+num(Math.abs(v)/1e6,n)
const cash=(v,n=2)=>v==null?'Unpriced':(v<0?'−':'')+'$'+num(Math.abs(v)/1e6,n)
const ending=q=>q.net==null?null:8e6+q.net
const tint=x=>x==null?'warn':x>0?'gain':x<0?'loss':''
const option=(v,x)=>'<option value="'+safe(v)+'">'+safe(x)+'</option>'
const tag=(t,v)=>{el(t).textContent=v}
const fill=(t,v)=>{el(t).innerHTML=v}
const date=t=>new Date(t*1000).toISOString().slice(0,16).replace('T',' ')
const brief=t=>date(t).slice(5,10)+' '+date(t).slice(0,4)
const month=t=>new Date(t*1000).toLocaleDateString('en-US',{month:'short',year:'2-digit',timeZone:'UTC'})
const metric=(k,s,v,h='',cls='',active=false)=>'<div class="metric'+(active?' chosen':'')+'"><div><b>'+safe(k)+'</b><small>'+safe(s)+'</small></div><div class="align"><strong class="'+cls+'">'+safe(v)+'</strong><small>'+safe(h)+'</small></div></div>'
const counter=(k,v,h='',cls='')=>'<div class="number"><span>'+safe(k)+'</span><b class="'+cls+'">'+safe(v)+'</b><small>'+safe(h)+'</small></div>'
const pair=x=>x?x.slice(0,-4):'Unknown'
const svgLine=(x1,y1,x2,y2,ink,dash='')=>'<line x1="'+x1+'" y1="'+y1+'" x2="'+x2+'" y2="'+y2+'" stroke="'+ink+'" stroke-dasharray="'+dash+'"/>'
const axis=(x,y,t,a='start')=>'<text x="'+x+'" y="'+y+'" text-anchor="'+a+'">'+safe(t)+'</text>'
let chosen=null
function plot(){
 if(!chosen || el('holds').hidden)return
 const {item,z}=chosen, w=Math.max(el('curve').clientWidth,185), h=w<390?167:198
 const left=5,right=w-57,top=11,btm=h-27
 const zero=Date.parse(item.start+'-01T00:00:00Z')/1000
 const max=Date.parse(item.end+'-01T00:00:00Z')/1000
 const vals=[8e6,...z.fixed.ledger.map(t=>t[11]),...z.renew.ledger.map(t=>t[11])]
 const floor=Math.min(...vals),ceil=Math.max(...vals),pad=Math.max((ceil-floor)*.09,3e4)
 const lo=floor-pad,hi=ceil+pad
 const x=t=>left+(right-left)*(t-zero)/(max-zero)
 const y=n=>top+(btm-top)*(hi-n)/(hi-lo)
 let text='<svg role="img" aria-label="Settled balances by sale date. Each line stops at its last completed sale." viewBox="0 0 '+w+' '+h+'" width="'+w+'" height="'+h+'">'
 for(let i=0;i<=3;i++){
   const m=hi-(hi-lo)*i/3
   text+=svgLine(left,y(m),right,y(m),'#304248','2 4')+axis(w-1,y(m)+4,cash(m),'end')
 }
 text+=svgLine(left,y(8e6),right,y(8e6),'#859ca4','4 4')
 text+=axis(left,h-3,month(zero))+axis(right,h-3,month(max-1),'end')
 if(w>370)text+=axis((left+right)/2,h-3,month((zero+max)/2),'middle')
 for(const [acct,col]of [[z.fixed,'#95baff'],[z.renew,'#65efbe']]){
   const steps=acct.ledger.map(t=>'H'+x(t[3]).toFixed(2)+'V'+y(t[11]).toFixed(2)).join('')
   if(steps)text+='<path d="M'+left+' '+y(8e6)+steps+'" fill="none" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" stroke="'+col+'"/>'
 }
 if(z.renew.gap){
   const start=x(z.renew.gap.missing)
   text+='<rect x="'+start+'" width="'+(right-start)+'" y="'+top+'" height="'+(btm-top)+'" fill="#ffc47b" opacity=".06"/>'
   if(right-start>90)text+=axis((start+right)/2,top+16,'No outcome','middle')
 }
 const t=z.renew.ledger[Number(el('sale').value)-1]
 if(t){
   text+=svgLine(x(t[3]),top,x(t[3]),btm,'#628a89','3 3')+'<circle cx="'+x(t[3])+'" cy="'+y(t[11])+'" r="4.75" fill="#64efbd" stroke="#102728" stroke-width="2"/>'
 }
 fill('curve',text+'</svg>')
}
function sale(){
 const z=chosen.z,idx=Number(el('sale').value),t=z.renew.ledger[idx-1]
 if(!t){tag('trade','No completed sale to show.');plot();return}
 const note='Sale '+idx+' of '+z.renew.sales+' · '+pair(t[1]),when=date(t[3])+' UTC'
 const why=(t[4]==='stop'?'Stop':'Scheduled exit')+(t[12]?' after '+t[12]+' extension'+(t[12]===1?'':'s'):'')
 fill('trade','<div class="saleMeta"><b>'+safe(note)+'</b><b class="'+tint(t[9])+'">'+signed(t[9],6)+'</b></div><div class="saleMeta"><small>'+when+' · '+safe(why)+'</small><small>Settled '+cash(t[11],4)+'</small></div>')
 el('sale').setAttribute('aria-valuetext',note+' · '+when+' · '+signed(t[9],6))
 plot()
}
function changeMarket(){
 const item=D.groups.find(v=>v.id===el('market').value),c=el('cost').value,z=item.costs[c],q=z.renew,f=z.fixed
 chosen={item,z}
 tag('when',item.period+' · UTC');tag('scope',q.gap?'Missing exit':'Simulated')
 el('scope').classList.toggle('alert',!!q.gap)
 tag('fixed',cash(ending(f)))
 fill('final',q.gap?'<span class="warn">Unpriced</span>':cash(ending(q))+'<small class="'+tint(q.net)+'">'+signed(q.net,4)+'</small>')
 const ref=z.benchmark
 fill('yardsticks',[
  ['Extend if still first',num(q.sales)+' sales · '+num(q.rolls)+' extensions',q],
  ['Sell every four days',num(f.sales)+' completed sales',f],
  ['Keep cash','No purchases',{net:0}],
  ['Buy and hold '+pair(ref.pair),ref.missing?num(ref.missing)+' hours missing':'One purchase',ref],
  ['Keep first purchase',pair(z.first.pair)+(z.first.missing?' · '+num(z.first.missing)+' hours missing':''),z.first]
 ].map(([label,n,v])=>metric(label,n,cash(ending(v)),v.net==null?'Outcome unknown':signed(v.net),tint(v.net))).join(''))
 tag('benchmark','Each row starts separately. Passive holds use one 62¢ purchase and leave the remaining cash alone.')
 const omit=z.omits.filter(o=>o.net!=null).sort((a,b)=>a.net-b.net)
 const trials=omit.filter(o=>o.net>0).length
 let note
 if(q.gap){
    note='<b>The price disappeared.</b> After '+q.sales+' completed '+(q.sales===1?'sale':'sales')+', '+safe(pair(q.gap.symbol))+' lacked a price at '+date(q.gap.missing)+' UTC. '+cash(q.cash,6)+' remained liquid. The open position cost '+cash(q.gap.committed,6)+'. Its final value is unknown.'
 }else if(q.net<=0){
    note=(q.net===0?'<b>Cash tied the rule.</b>':'<b>Keeping cash did better.</b>')+' The extension rule '+(q.net===0?'matched cash.':'lost '+cash(-q.net,6)+' after costs.')+(f.net==null?' The scheduled sale is unpriced.':' The difference against the regular four-day sale was '+signed(q.net-f.net,6)+'.')
 }else if(omit.length&&omit[0].net<=0){
    note='<b>One coin changes the answer.</b> Without '+safe(pair(omit[0].pair))+' the same rule finishes at '+cash(8e6+omit[0].net,4)+'. '+(z.first.net>q.net?'Keeping the first purchase finished at '+cash(ending(z.first))+'.':'This gain depends on the coin selection.')
 }else{
    note='<b>A positive replay.</b> '+(q.sales<100?'There were fewer than 100 sales. ':'')+(omit.length<7?'Some exclusions lack a price. ':'')+'Passing every original check still requires independent evidence, realistic costs and usable routes.'
 }
 const status=item.full_criteria?'The original full-period test passed. This is research only.':'The original full-period test did not pass.'
 fill('verdict',note+'<p style="margin-top:8px">'+status+'</p>')
 tag('restart',trials+' of 7 above $8 · '+(7-omit.length)+' unpriced')
 fill('cuts',z.omits.map(v=>'<div class="cut"><span>Without '+safe(pair(v.pair))+'</span><b class="'+tint(v.net)+'">'+signed(v.net,3)+'</b><small>'+v.sales+' sales</small></div>').join(''))
 fill('totals',counter('Price change',signed(q.gross),'Before costs',tint(q.gross))+counter('Costs on sales',cash(q.fees,4),'For completed positions')+counter('Closed result',signed(q.closed,6),num(q.wins)+' winning sales',tint(q.closed))+counter('Largest settled drop',cash(q.tail,4),q.stops+' stop exits'))
 tag('costlegend',({standard:'0.20% and $0.0031 per side.',lower:'0.10% and $0.00031 per side.',stress:'0.50% and $0.0062 per side.',sale15:'0.20% and $0.0031 per side with a further 0.15% reduction on sale.'})[c]+' The amounts above refer only to completed extension-strategy positions, including sales with no renewal.')
 el('sale').max=Math.max(1,q.sales);el('sale').value=Math.max(1,q.sales);el('sale').disabled=q.sales===0
 sale()
}
