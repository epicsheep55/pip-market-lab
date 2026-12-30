'use strict'
const $=id=>document.getElementById(id),d=JSON.parse($('data').textContent)
const coins=['WSOL','JUP','RAY','PYTH']
const labels={short:'17 minutes',next:'Next start',full:'First to last',same:'Same snapshot'}
const fmtToken=k=>k==='WSOL'?'Wrapped SOL':k
const stamp=t=>t==null?'—':new Date(t*1000).toISOString().slice(11,16)
const time=t=>t==null?'Unavailable':new Date(t*1000).toISOString().slice(11,19)
const tone=x=>x==null||x===0?'':x>0?'gain':'loss'
const sign=x=>x>0?'+':x<0?'−':''
const avg=f=>{if(f==null)return null;let [a,b]=f.split('/');return Number(a)/Number(b||1)}
const plain=(x,n=3)=>x==null?'—':Math.abs(x).toFixed(n)
const cents=(x,add=true)=>{if(x==null)return '—'
 const a=Math.abs(x/1e9)
 return (add?sign(x):'')+(a!==0&&a<.0005?a.toPrecision(2):plain(a))+'¢'}
const usd=x=>x==null?'—':'$'+(x/1e6).toFixed(6)
const value=x=>x==null?'Unavailable':x.toLocaleString('en-US')
const write=(x,signed=true)=>'<span class="'+tone(x)+'">'+cents(x,signed)+'</span>'
const pair=(what,val)=>'<dt>'+what+'</dt><dd>'+val+'</dd>'
const safe=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')
const group=(id,obj)=>{const el=$(id);el.replaceChildren();for(const spec of obj){
 const b=document.createElement('button');b.type='button';b.setAttribute('aria-pressed',String(spec.chosen))
 b.className=spec.cls||'';b.innerHTML=spec.label;b.onclick=()=>{spec.set();draw();$(id).children[spec.i]?.focus({preventScroll:true})}
 el.append(b)}}
let coin='WSOL',phase='short',cost='reuse',pos=0
function identify(){
 const state=d.terms[cost],delta=(state.cost-723662e5)
 $('meta').textContent='27 Dec 2026 · UTC · '+(d.prefix-1)+' of 8 scheduled starts · Each comparison is hypothetical'

 $('about').textContent=(coin==='WSOL'?'Wrapped SOL is a reference. Pip’s wallet excludes it as a purchase target. ':'')+
   'Each sale needs at least '+usd(state.flat)+' to cover the purchase and '+cents(delta,false)+' in modeled charges'+
   (state.locked?' and tied-up cash.':'.')+' Assumes $1 per USDC.'
 $('checks').textContent='Offline · Two independent calculations · '+d.proof.sales+' sales checked against the pool study, including gaps.'
 group('choices',coins.map((x,i)=>({chosen:coin===x,label:fmtToken(x),i,set(){coin=x;pos=0}})))
}
function cards(){
 const a=d.aggregate[coin].detail
 group('scheduleCards',Object.keys(labels).map((x,i)=>{
  const s=a[x],m=s[cost],v=avg(m.avg)
  const note=s.planned? (s.priced?s.priced+' / '+s.planned+' priced · '+m.positive+' up':'0 / '+s.planned+' priced'):'Pending'
  return {i,cls:'tile',chosen:x===phase,label:'<span>'+labels[x]+'</span><strong class="'+tone(v)+'">'+cents(v)+'</strong><small>'+note+'</small>',set(){phase=x;pos=0}}
 }))
 const c=a[phase],m=c[cost]
 $('insight').textContent=c.priced?('Of '+c.priced+' priced '+(c.priced===1?'example':'examples')+', '+c.gross.positive+' sold above the purchase amount. '+m.positive+' finished ahead after costs. '+(c.planned-c.priced)+' had no usable sale price.'):(c.planned?'No complete prices in this group. Blank results stay out of the average.':'This comparison needs a later observation.')
}
function plot(){
 const rs=d.rows.filter(x=>x.asset===coin&&x.kind===phase)
 if(pos>=rs.length)pos=0
 $('pick').textContent=fmtToken(coin)+' · '+labels[phase]
 $('coverage').textContent=rs.filter(x=>x.sale!=null).length+' / '+rs.length+' priced'
 const max=Math.max(1,...rs.map(x=>Math.abs(x.net?.[cost]||0)))
 group('plot',rs.map((r,i)=>{
    const x=r.net?.[cost],w=x==null?0:Math.abs(x)/max*49
    const color=tone(x),begin=x<0?50-w:50
    const bar=x==null?'<span class="track unknown"></span>':'<span class="track '+color+'">'+(x===0?'':'<i style="--x:'+begin+'%;--w:'+w+'%"></i>')+'</span>'
    const label='<span>'+stamp(d.due[r.origin])+'</span>'+bar+'<span class="'+color+'">'+(x==null?'No price':cents(x))+'</span>'
    return {i,label,chosen:pos===i,cls:'plotrow',set(){pos=i}}
 }))
 if(!rs.length){$('plot').textContent='No completed interval yet.'}
 receipt(rs[pos])
}
function receipt(r){
 if(!r){$('times').textContent='Awaiting the next reading';$('receipt').replaceChildren();return}
 const model=d.terms[cost]
 $('times').textContent=stamp(d.due[r.origin])+' → '+stamp(d.due[r.end])+' UTC'
 let txt='<p class="note">Recorded times '+time(d.clocks[r.origin].clock)+' → '+time(d.clocks[r.end].clock)+'.</p>'
 const amount=r.entry==null?'—':(r.entry/(coin==='WSOL'?1e9:1e6)).toFixed(coin==='WSOL'?9:6)+' '+coin
 if(r.sale==null){
   $('receipt').innerHTML=txt+'<dl>'+pair('Modeled quantity',amount)+'</dl><div class="inside"><b>No usable price</b><p class="note">'+safe(r.why)+'. This example has no assumed gain or loss.</p></div>'
   return
 }
 txt+='<dl>'+pair('Purchase','$0.723662')+pair('Modeled quantity',amount)+pair('Sale',usd(r.sale))+
   pair('Change after pool costs',write(r.gross))+pair('Two network charges','−'+cents(2*model.reserve,false))+
   pair('Deposit set aside',model.locked?'−'+cents(model.locked*6129,false):'None')+'</dl>'
 txt+='<div class="inside"><h3>'+write(r.net[cost])+' after costs</h3>'
 txt+='<p class="note">'+(r.fee_room==null?'Even without network fees, the sale would not beat cash.':'With existing accounts, the largest equal charge that leaves a gain is '+value(r.fee_room)+' lamports each way.')+'</p></div>'
 txt+='<p class="note">This example needs '+cents(model.entry,false)+' of an 82¢ purchase limit and sets aside '+cents(model.reserve,false)+' separately for the sale.</p>'
 $('receipt').innerHTML=txt
}
function turnover(){
 const t=d.aggregate[coin].turnover
 $('matchName').textContent=fmtToken(coin)
 if(!t){
   $('turn').innerHTML='<p>'+(d.prefix<9?'Waiting for the last scheduled reading.':'Incomplete comparison. One or more prices are missing.')+'</p>'
   $('bridge').textContent='Seven extra round trips add 4.2903¢ in modeled network charges. This cost alone cannot tell us which schedule did better.'
 }else{
   const element=(k,n)=>'<div><small>'+k+'</small><strong class="'+tone(n)+'">'+cents(n)+'</strong></div>'
   $('turn').innerHTML=element('One long hold',t.once)+element('Eight short holds',t.shorts)+element('Fees avoided',t.saved)+element('Long minus short',t.change)
   $('bridge').textContent='Before network fees, the single hold differed by '+cents(t.gross)+'. Paying for two transactions instead of sixteen saved 4.2903¢. '+
       (t.change===0?'The totals tied.':(t.change>0?'The longer hold':'The eight short holds')+' finished ahead by '+cents(t.change,false)+'.')
 }
 $('match').innerHTML=coins.map(c=>{
    const q=d.aggregate[c].matched
    return '<div class="inside"><strong>'+fmtToken(c)+'</strong><p>'+q.paired+' / '+q.planned+' paired</p><p>Next start better '+q.next_won+'</p><p>17 min better '+q.short_won+'</p><p>Tied '+q.ties+'</p></div>'
 }).join('')
}
function draw(){identify();cards();plot();turnover()}
$('cost').onchange=e=>{cost=e.target.value;draw()}
draw()
