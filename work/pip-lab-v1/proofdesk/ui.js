const el=k=>document.getElementById(k), put=(k,v)=>el(k).textContent=v, val=k=>el(k).value
const num=(x,p=0)=>x.toLocaleString('en-US',{minimumFractionDigits:p,maximumFractionDigits:p})
const usd=(x,p=2)=>(x<0?'−':'')+'$'+num(Math.abs(x),p)
const compact=x=>{const a=Math.abs(x);return (x<0?'−':'')+(a>=1000?num(a/1e3,a>=1e4?0:1)+'k':num(a))}
const pp=x=>(x>0?'+':'')+num(x,3)+' pp'
const modes={
 persistent:'Six active accounts. Replace 5% each month on average. Actual monthly hours can vary.',
 short:'Three months per project. One new client per month, three active and all pay.',
 full:'Three months per project. Two new clients per month, six active and all pay.',
 nonpayer:'Six active projects. Two new clients a month and one of six invoices goes unpaid.'
}
const txt=(tag,x,cls='')=>{const t=document.createElement(tag);t.textContent=x;t.className=cls;return t}
function reveal(b){
 const zone=el('matrix')
 if(!b||zone.scrollWidth<=zone.clientWidth)return
 const left=zone.querySelector('.rowLab').getBoundingClientRect().right+4
 const right=zone.getBoundingClientRect().right-4
 const r=b.getBoundingClientRect()
 if(r.left<left)zone.scrollLeft+=Math.floor(r.left-left)
 else if(r.right>right)zone.scrollLeft+=Math.ceil(r.right-right)
}
el('matrix').addEventListener('focusin',e=>reveal(e.target.closest('button')))
window.addEventListener('resize',()=>reveal(el('matrix').querySelector('button:focus')||el('matrix').querySelector('button[aria-pressed=true]')))
function table(mode){
 const rows=dataset.filter(t=>t.mode===mode)
 const first=txt('div','Trials','lab rowLab'),zone=el('matrix')
 zone.replaceChildren(first)
 const rates=[...new Set(rows.map(t=>t.treatment_pct))]
 for(const r of rates)zone.append(txt('div',r+'%','lab'))
 let i=0
 for(const t of rows){
  if(i%rates.length===0)zone.append(txt('div',num(t.per_side),'lab rowLab'))
  const y=t.conservative,cls=y.at_goal?'hit':y.net<0?'neg':'miss'
  const b=txt('button',(y.at_goal?'✓':'')+compact(y.net),'cell '+cls)
  b.dataset.n=t.per_side;b.dataset.r=t.treatment_pct
  b.title=num(t.per_side)+' per version, '+t.treatment_pct+'% paying, '+usd(y.net)+' after labor. '+(y.at_goal?'Clears goal':'Below goal')
  b.setAttribute('aria-label',b.title)
  b.addEventListener('click',()=>{el('size').value=t.per_side;el('rate').value=t.treatment_pct;refresh(false)})
  b.addEventListener('keydown',e=>{
   const k=({ArrowLeft:i=>Math.max(0,i-1),ArrowRight:i=>Math.min(29,i+1),ArrowUp:i=>i>=6?i-6:i,ArrowDown:i=>i<24?i+6:i,Home:i=>0,End:i=>29})[e.key]
   if(!k)return
   e.preventDefault();const buttons=[...zone.querySelectorAll('button')]
   const next=buttons[k(buttons.indexOf(b))];next.focus();reveal(next)
  })
  zone.append(b);i++
 }
}
function refresh(changeMode=false){
 const mode=val('mode'),n=Number(val('size')),p=Number(val('rate'))
 const t=dataset.find(x=>x.mode===mode&&x.per_side===n&&x.treatment_pct===p)
 if(!t)throw Error('Example unavailable')
 document.body.dataset.selection=[mode,n,p].join('-')
 if(changeMode)table(mode)
 for(const b of el('matrix').querySelectorAll('button')){
  const active=Number(b.dataset.r)===p&&Number(b.dataset.n)===n
  b.setAttribute('aria-pressed',String(active));b.tabIndex=active?0:-1
 }
 reveal(el('matrix').querySelector('button[aria-pressed=true]'))
 const lo=t.conservative,pt=t.point
 el('knife').hidden=!(mode==='full'&&n===5000&&p===13)
 put('picked',num(n)+' per version · '+p+'% paying · '+usd(lo.net)+' after labor')
 put('assignments','Each client has '+num(2*n)+' new trials. The original version gets '+num(t.control)+' payments and the new version gets '+num(t.treated)+'.')
 put('pattern',modes[mode])
 put('oldCount',num(t.control));put('newCount',num(t.treated));put('newLabel','New · '+p+'%')
 put('point',usd(pt.net));put('lower',usd(lo.net))
 el('lower').className='huge '+(lo.at_goal?'up':lo.net>=0?'gold':'down')
 put('pointHow',num(t.observed_extra)+' extra payments per client')
 if(t.observed_extra<0)put('pointHow',num(-t.observed_extra)+' fewer payments per client')
 put('lowerHow',num(Math.abs(t.lower_extra),2)+(t.lower_extra<0?' fewer':' extra')+' per client, estimated')
 put('status',lo.at_goal?'Clears the arithmetic by '+usd(lo.margin):usd(-lo.margin)+' short under the stricter rule')
 put('reason','At this volume, each paying client would need at least '+num(t.need_strict)+' extra first payments to clear the stricter target. The example gives '+(t.observed_extra<0?num(-t.observed_extra)+' fewer':num(t.observed_extra)+' extra')+'.')
 put('trials',num(t.trials_month));put('hours',num(t.hours,t.hours%1?1:0));put('fee',usd(t.need_fee))
 put('timing','You serve '+t.active+' clients and collect from '+t.paying+' if a fee is earned. The first two months bring in $0. Allow another 10 hours to launch.')
 const details=[
  ['Rate change¹',pp(t.change_pp),pp(t.lower_pp)],
  ['Profit before our fee',usd(pt.client_gain),usd(lo.client_gain)],
  ['Fee per payer',usd(pt.one_fee),usd(lo.one_fee)],
  ['Total collected',usd(pt.received),usd(lo.received)],
  ['Work at $40 per hour',usd(-t.labor),usd(-t.labor)],
  ['Monthly surplus',usd(pt.net),usd(lo.net)]
 ]
 el('steps').replaceChildren(...details.map(([k,a,b])=>{const tr=document.createElement('tr'),th=txt('th',k);th.scope='row';tr.append(th,txt('td',a),txt('td',b));return tr}))
 put('feeNote','¹ pp means percentage points. Gross fees require '+t.need_extra+' extra payments per payer on the observed rule or '+t.need_strict+' on the stricter rule to hit $4,000 after labor. Calculations use unrounded amounts.')
}
for(const k of ['mode','size','rate'])el(k).addEventListener('change',()=>refresh(k==='mode'))
for(const [id,m] of [['thin','full'],['doubt','nonpayer']])el(id).addEventListener('click',()=>{
 el('mode').value=m;el('size').value='5000';el('rate').value='13';refresh(true)
})
el('reset').addEventListener('click',()=>{
 el('mode').value='persistent';el('size').value='2000';el('rate').value='13';refresh(true)
})
refresh(true)
