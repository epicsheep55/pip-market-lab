const specs=[
 ['high','Prior high',[[100,'$100'],[1000,'$1,000']]],
 ['shock','Initial market move',[[-50,'−50%'],[-30,'−30%'],[0,'Flat'],[20,'+20%']]],
 ['path','Next eight periods',[['flat','All flat'],['gain','Eight +10% gains'],['early','Loss first'],['late','Loss last']]],
 ['fees','Fees per side',[['base','0.2%'],['stress','0.5% + $0.05']]],
 ['reseed','Restart test',[['no_draw','Keep cash'],['repeat','Reserve & lose']]],
 ['cap','Ticket rules',[['original','Current caps'],['relaxed','Relaxed test']]]
]
const presets={
 current:['1000','-50','gain','base','repeat','original'],shock:['1000','-50','gain','base','repeat','relaxed'],
 good:['1000','0','gain','base','repeat','relaxed'],gap:['100','-50','gain','base','repeat','relaxed']
}
const pickers=specs.map(r=>r[0]), floorIndex=new Map(floor.cases.map((r,i)=>[r[0],i]))
const unpack=(keys,v)=>Object.fromEntries(keys.map((k,j)=>[k,v[j]]))
const gateTitles={wait:'Waiting after a loss',fundable:'Funding capacity only',too_small:'Below the minimum',permanent_halt:'Drawdown stop',sale_unresolved:'Unsold position',no_new_profit:'No eligible profit',original_cap:'Ticket cap'}
const caseStatus={permanent_halt:'Stopped after loss',sale_unresolved:'Sale unresolved',complete:'All periods measured'}
let lockLevel=80,j=0,activeCase
function preset(k){
 pickers.forEach((id,i)=>$(id).value=presets[k][i])
 lockLevel=80
 j=k==='good'?1:0
 renderCases()
}
function prepareCore(){
 $('scenarios').innerHTML=specs.map(([id,title])=>`<label>${title}<select id="${id}"></select></label>`).join('')
 for(const [id,title,pairs]of specs){
   options(id,pairs,pairs[0][0])
   $(id).onchange=()=>{j=0;renderCases()}
 }
 all('[data-preset]').forEach(b=>b.onclick=()=>preset(b.dataset.preset))
 preset('current')
}
function caseFor(pct){
 const [m,s,b,c,r,f]=pickers.map(id=>$(id).value)
 const index=floorIndex.get([m,pct,s,b,c,r,f].join('/'))
 return {s:unpack(floor.case_columns,floor.cases[index]),rows:floor.events[index].map(r=>unpack(floor.event_columns,r))}
}
function renderCases(){
 const prefs=pickers.map(id=>$(id).value)
 for(const b of all('[data-preset]'))b.setAttribute('aria-pressed',presets[b.dataset.preset].join('/')===prefs.join('/'))
 const cases=[100,90,80].map(caseFor)
 $('floorCards').innerHTML=cases.map(({s})=>{
  const title=`<span class="floorLabel">${s.floor_pct}% of Core <i></i></span>
    <span class="amount">${money(s.ending_cash)}</span>
    <small>Floor starts at ${money(s.initial_floor,false,0)}</small><small>Final cash</small>
    <span class="brief ${s.frozen?'miss':'pale'}">${caseStatus[s.status]} · ${s.conditional_seeds} reserved</span>`
  return btn(title,s.floor_pct,lockLevel,'floorCard')
 }).join('')
 all('button',$('floorCards')).forEach(b=>b.onclick=()=>{lockLevel=+b.dataset.key;renderCases();$('floorCards').querySelector('[aria-pressed=true]').focus({preventScroll:true})})
 activeCase=cases.find(v=>v.s.floor_pct===lockLevel)
 const {s,rows}=activeCase, limited=s.order_cap==='original'
 const txt=limited?'Current ticket test. The 82¢ cap blocks every $5 minimum purchase, regardless of the illustrated balance.':'Relaxed test only. This removes the 82¢ and 10% per-order caps. No live limit has changed.'
 $('modeNote').innerHTML='<strong>'+txt+'</strong> The model assumes a complete Growth loss and a separate 30% stop. It requires a 15% sale buffer, so the minimum budget is '+(s.costs==='base'?'$5.894118':'$5.961765')+'. None of the 768 examples approved a restart.'
 set('caseLabel',s.floor_pct+'% locked initially · '+money(s.initial_growth,false,0)+' Growth')
 set('eventTitle',money(s.initial_floor,false,0)+' held in cash, '+money(s.risk_basis,false,0)+' initial budget outside the floor')
 const arr=floor.moves[s.path]
 const sequence=arr.every(k=>k===arr[0])?arr[0]===0?'Eight flat periods.':'Eight successive 10% gains.':s.path==='early'?'One 35% drop followed by seven 25% gains.':'Seven 25% gains followed by a 35% drop.'
 set('pathNote',rows.length===1?'The first loss stops this case. Later periods never run.':sequence+' Periods last 28 days. Amounts in the bars include unsold estimates when present.')
 const max=Math.max(s.milestone,...rows.map(t=>t.marked_total))
 $('cashbars').innerHTML=rows.map((r,i)=>{
  const values=[r.locked,r.cash_above_floor,r.escrow_after,r.unpaid_mark||0]
  return btn(`<span>${i?'Day '+r.day:'Loss'}</span><span class="bar" aria-hidden="true">${values.map((x,k)=>`<i class="block${k}" style="width:${x*100/max}%"></i>`).join('')}</span><b>${money(r.marked_total)}</b>`,i,j,'period')
 }).join('')
 all('button',$('cashbars')).forEach(b=>b.onclick=()=>breakdown(+b.dataset.key))
 breakdown(Math.min(j,rows.length-1))
}
function breakdown(i){
 j=i
 const {s,rows}=activeCase,r=rows[j]
 all('.period',$('cashbars')).forEach(b=>b.setAttribute('aria-pressed',+b.dataset.key===j))
 set('eventLabel','Day '+r.day+' · Market '+(r.change_pct>0?'+':'')+r.change_pct+'%')
 set('gateTitle',gateTitles[r.gate])
 const basic=[
  ['Cash at start',r.before],['Growth lost',-r.growth_lost],['Core invested with fees',r.debit],['Sale proceeds',r.proceeds],['Cash after settlement',r.cash_before_seed],
  ['Locked in Core',r.locked],['Other Core cash',r.cash_above_floor],['Reserved for Growth',r.escrow_after],['Unsold estimate',r.unpaid_mark],
  ['Eligible before reservation',r.fresh_before_seed],['Total including estimates',r.marked_total]]
 const show=(cells,n)=>cells.map(([name,value])=>row(name,value===null?'—':money(value,false,n),value<0?'neg':name==='Locked in Core'?'pos':name==='Unsold estimate'&&value?'miss':'')).join('')
 $('eventRows').innerHTML=show(basic,2)
 const extras=[['Floor at start',r.floor_before],['Cash including the floor while invested',r.cash_during_investment],['Combined exposure',r.combined_exposure],['Buy fee',r.buy_fee],['Sell fee',r.sell_fee],['Net Core change',r.realized_change],['Cost of unsold lot',r.open_debit],['Newly locked',r.increased_lock],['Ceiling for new stake',r.funding_ceiling],['Core cash remaining',r.remaining_core_cash]]
 $('exact').innerHTML=show([...basic,...extras],6)
 let why=floor.dictionary.gates[r.gate]
 if(r.gate==='fundable')why=r.conditional_seed?'This is a hypothetical reservation. The next period loses that entire stake.':'This period has funding capacity. No stake was reserved because the test retains cash or has no next period.'
 if(r.gate==='sale_unresolved')why='The lot fell below the $5 sale minimum. Only '+money(r.cash_before_seed)+' is in cash. The unsold estimate cannot pay for a restart. The 30% drawdown stop also applies.'
 if(r.gate==='permanent_halt')why='The modeled loss reached 30% of the account high. This example stops even if some cash remains.'
 if(s.order_cap==='original'&&s.risk_basis>0&&r.gate==='no_new_profit')why='The original cap blocks a purchase. No fresh Core income was generated.'
 if(!s.risk_basis&&r.gate==='no_new_profit')why='All of Core is set aside as nominal cash. There is no investment budget in this case.'
 set('reason',why)
}
