'use strict'
const $=id=>document.getElementById(id)
const {proof,model,dates,first,last}=JSON.parse($('input').textContent)
const {total:t,halves,random,records}=model.analysis
const by=new Map(records.map(o=>[o.start,o]))
const val=(v,tag='',p=3)=>v==null?'—':(v>0?'+':'')+v.toFixed(p)+tag
const count=(v,key)=>v+' '+key+(v===1?'':'s')
const pp=v=>val(v,' pp'),pct=v=>val(v,'%'),code=v=>v==null||v===0?'':v>0?'up':'down'
const money=v=>v==null?'—':v.toLocaleString('en-US',{maximumFractionDigits:14})
const has=r=>r.rows.some(p=>p.repeat)
const focus=r=>r.state==='priced'&&has(r)&&r.rows.some(p=>!p.repeat)
function node(tag,txt,style=''){const v=document.createElement(tag);v.textContent=txt;v.className=style;return v}
function box(lbl,v,help,c=''){
 const a=node('div','','card')
 a.append(node('span',lbl),node('b',v,c),node('small',help))
 $('summary').append(a)
}
function item(id,label,value,c=''){
 const a=node('div','','line metric')
 a.append(node('span',label),node('b',value,c))
 $(id).append(a)
}
function topmatter(){
 $('dates').textContent=first+' – '+last+' UTC'
 const orig=t.original,skip=t.with_cooldown
 let text=''
 if(!t.matched)text='No complete start with a pick has a comparable result.'
 else if(!t.starts_with_skip)text='There were no repeated leaders in the priced sample. The two rules made the same choices.'
 else{
   text=t.change===0?'The two rules tied on average.':t.change>0?'Skipping repeats improved the average.':'Skipping repeats lowered the average.'
   if(skip<0&&orig<0)text+=' Both still trailed cash.'
   else if(skip===0)text+=' The skip rule tied cash.'
   else if(skip>0)text+=' The skip rule beat cash within this sample.'
   else text+=' The skip rule trailed cash.'
 }
 $('headline').textContent=text+' One short window cannot establish a profitable strategy.'
 $('effect').textContent=pp(t.change);$('effect').className=code(t.change)
 const obs=t.observations
 box('Original rule',pct(t.original),t.original_positive+' positive starts',code(t.original))
 box('Skipping repeats',pct(t.with_cooldown),t.retained_positive+' positive starts',code(t.with_cooldown))
 box('Skipped signals',obs.repeat||0,count(obs.repeat_negative||0,'loss')+' avoided · '+count(obs.repeat_positive||0,'gain')+' missed')
 box('Populated and priced',t.matched+' / '+t.starts,t.starts_with_skip+' starts with repeats')
 $('scope').textContent='The skip rule ignores a category’s leader if it led in either of the two previous observations. Its share stays in cash. '+t.empty+' starts had no pick, '+t.unpriced+' lacked a later price and '+t.invalid+' lacked valid context.'
 item('comparison','Expected change from skipping at random',pp(t.expected),code(t.expected))
 item('comparison','Repeat rule minus random expectation',pp(t.less_uniform),code(t.less_uniform))
 item('comparison','New minus repeated picks, same start',pp(t.fresh_less_repeat),code(t.fresh_less_repeat))
 item('comparison','Starts with both kinds of pick',String(t.within_starts))
 $('chance').textContent=random?random.at_least.toLocaleString('en-US')+' of 10,000 simulated schedules matched or beat the repeat rule. '+(proof.control.exact_at_least!=null?'Counting every schedule gives '+proof.control.exact_at_least+' of '+proof.control.ways+'.':''):'There are no priced outcomes to compare.'
 item('reason','Fixed cost avoided',pp(proof.fixed),code(proof.fixed))
 item('reason','Price movement forgone',pp(proof.movement),code(proof.movement))
 item('reason','First 26 scheduled starts',pp(halves[0].change))
 item('reason','Last 26 scheduled starts',pp(halves[1].change))
 item('reason','Without the best start for skipping',pp(t.without_best))
 $('sensitivity').textContent='Rounding can affect the displayed sum. The gain or loss given up already reflects how the deduction changes with the sale price. A dash means evidence was unavailable.'
 const coins=Object.keys(t.omit_base).sort()
 $('base').hidden=coins.length===0
 if(coins.length)for(const b of coins){const v=node('option',b);v.value=b;$('base').append(v)}
 $('audit').textContent='The independent calculation matched '+proof.checks.toLocaleString('en-US')+' fields. Its control tests use exact arithmetic to compare each possible omitted set within a start. The original score and voting rules stay fixed.'
 mute()
}
function mute(){
 const coin=$('base').value,m=t.omit_base[coin]
 $('mute').textContent=m?'Removing '+count(m.uses,'occurrence')+' of '+coin+' from the effect changes the average gap from '+pp(t.change)+' to '+pp(m.without)+'.':'No repeated base contributed to this comparison.'
}
let cur,visible
function reset(){
 const mode=$('mode').value
 const subset=group=>{
  const z=by.get(group.start)
  switch(mode){
   case 'repeated':return Boolean(z)&&has(group)
   case 'improved':return z?.change>0
   case 'worse':return z?.change<0
   case 'mixed':return focus(group)
   case 'unknown':return ['invalid_context','unpriced'].includes(group.state)
   default:return true
  }
 }
 visible=model.outcomes.filter(subset).map(r=>r.start)
 $('calendar').replaceChildren()
 for(const g of model.outcomes){
   const e=by.get(g.start),s=e?e.change:null
   const type=s==null?(g.state==='empty'?'':'warn'):code(s)
   const icon=s==null?(g.state==='empty'?'○':'?'):s===0?'=':s>0?'+':'−'
   const title='Start '+g.start+' · '+dates[g.start]+' UTC · '+(s==null?(g.state==='empty'?'no pick':'incomplete'):pp(s))
   const b=node('button',String(g.start),type)
   b.title=title;b.append(node('b',icon));b.setAttribute('aria-label',title)
   b.disabled=!subset(g);b.dataset.time=g.start;b.onclick=()=>show(g.start)
   $('calendar').append(b)
 }
 const first=model.outcomes.find(g=>subset(g)&&focus(g))||model.outcomes.find(g=>subset(g)&&by.has(g.start)&&has(g))||model.outcomes.find(subset)
 show(first?.start)
}
function show(slot){
 cur=slot
 for(const b of $('calendar').children)b.setAttribute('aria-pressed',String(Number(b.dataset.time)===slot))
 const index=visible.indexOf(slot),g=model.outcomes.find(o=>o.start===slot)
 $('prev').disabled=index<=0
 $('next').disabled=index<0||index+1>=visible.length
 $('caption').textContent=g?'#'+slot+' · '+dates[slot]+' UTC':'No matches'
 $('ledger').replaceChildren();$('inside').hidden=true
 if(!g){$('context').textContent='No starts match this filter.';return}
 if(g.state==='invalid_context'){$('context').textContent='Missing or disputed data at '+g.unavailable.map(n=>'#'+n).join(', ')+'. This start cannot be assessed.';return}
 if(g.state==='empty'){$('context').textContent='The nine categories produced no passing leader.';return}
 const active=by.get(slot),labels=Array.from(document.querySelectorAll('th')).map(v=>v.textContent)
 const line=active?'Each coin receives 1/'+g.rows.length+' of this price comparison. '+active.skipped+' of the weights stayed in cash under the skip rule.':'At least one sale price was missing. This entire start stays out of the primary result.'
 $('context').textContent=line+ (g.rows.some(r=>r.quote_switch)?' * The earlier quote currency differed.':'')
 $('inside').hidden=false
 for(const r of active?.leaders??g.rows){
   const tr=node('tr','')
   const cols=[r.base+' / '+r.quote,r.repeat?r.distance.map(n=>'#'+(slot-n)).join(', ')+(r.quote_switch?' *':''):'New',r.yes+'/12',money(r.ask),money(r.bid),pct(r.net),r.repeat?'Skip':'Keep']
   cols.forEach((v,i)=>{
     const td=node('td',v,i===5?code(r.net):i===6&&r.repeat?'warn':'')
     td.dataset.label=labels[i];tr.append(td)
   })
   $('ledger').append(tr)
 }
 $('math').textContent=active?'Original '+pct(active.original)+' · Skip repeats '+pct(active.with_cooldown)+' · Difference '+pp(active.change)+' · Expected for the same number skipped at random '+pp(active.uniform):'Comparison unavailable. Returns were left blank to avoid scoring only the available prices.'
}
$('prev').onclick=()=>show(visible[visible.indexOf(cur)-1])
$('next').onclick=()=>show(visible[visible.indexOf(cur)+1])
$('mode').onchange=reset;$('base').onchange=mute
topmatter();reset()
