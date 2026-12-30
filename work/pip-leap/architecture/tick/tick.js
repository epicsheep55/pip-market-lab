'use strict'
const $=id=>document.getElementById(id),data=JSON.parse($('input').textContent)
const {d,items,interval,timing,explain}=data
const time=(t,s=false)=>new Date(t*1000).toISOString().slice(11,s?19:16)
const date=t=>new Date(t*1000).toLocaleDateString('en-GB',{timeZone:'UTC',day:'numeric',month:'short'})
const when=t=>date(t)+' '+time(t)
const fmt=(v,n=3)=>v==null?'—':v.toLocaleString('en-US',{maximumFractionDigits:n,minimumFractionDigits:n})
const pct=(v,n=3)=>v==null?'—':(v>0?'+':'')+fmt(v,n)+'%'
const rate=v=>v==null?'—':fmt(100*v,1)+'%'
const point=v=>v==null?'—':(v>0?'+':'')+fmt(v,3)+' pp'
const val=v=>v==null?'—':v.toLocaleString('en-US',{maximumFractionDigits:14})
const color=v=>v==null||v===0?'':v>0?'up':'down'
const words=(n,one,many=one+'s')=>n+' '+(n===1?one:many)
const parts=(a,b)=>a===b?String(a):a+'–'+b
const range=(a,b)=>a==null?'—':a===b?rate(a):rate(a)+' to '+rate(b)
function el(tag,text='',cls=''){
 const v=document.createElement(tag);if(text!=='')v.textContent=text;if(cls)v.className=cls;return v
}
function metric(k,a,b,c=''){
 const o=el('div','','metric');o.append(el('span',a),el('b',b,c));$(k).append(o)
}
function card(k,a,b,c,bclass=''){
 const o=el('div','','card');o.append(el('span',a),el('b',b,bclass),el('small',c));$(k).append(o)
}
function option(k,value,text){
 const o=el('option',text);o.value=value;$(k).append(o)
}
const names=['Market risk ★','Liquidity ★','Turnover','Activity','Direction','Day range','Avg. price','Overheating','Best bid','Best ask','5 min move','15 min move']
const labels={up:'Switch on one tick up',down:'Switch on one tick down',both:'Switch in both directions',neither:'No switch',ambiguous:'Rounding uncertain',unsupported:'Missing evidence'}
const matches=(r,g)=>g==='flags'?r.passed:g==='nines'?!r.passed:g.startsWith('yes')?r.passed&&r.yes===Number(g.slice(3)):r.passed&&r.case?.in_book===Number(g.slice(-1))
const state=(r,m)=>r.states[m]
const switchSeen=s=>['up','down','both'].includes(s)
let slot=0,shows=[],index=0
function header(){
 const v=d.cohorts.flags.linked,z=d.price.flags.overall
 $('period').textContent=when(data.start)+' – '+when(data.start+(d.n-1)*1200)+' UTC'
 $('coverage').textContent=d.observed.length+' / '+d.n
 let h=v.resolved?v.changed+' of '+words(v.resolved,'testable flag')+' lost approval after a one-tick change in at least one direction.':'There were no public flags we could test in both directions.'
 if(v.resolved<v.total)h+=' '+(v.total-v.resolved)+' more could not be resolved.'
 h+=z.paired?' Of '+words(z.paired,'flag')+' with a later price, '+z.net_positive+' beat cash after the assumed cost.':' There were no paired flag prices.'
 $('topline').textContent=h
 for(const [k,title] of [['overall','All flags'],['sensitive','Flag lost in the test'],['stable','Still flagged'],['ambiguous','Rounding uncertain'],['unsupported','Test unavailable']]){
  const g=d.price.flags[k]
  metric('comparison',title+' · '+g.paired+'/'+g.count+' priced',g.paired?pct(g.net)+' · '+g.net_positive+' positive':'—',color(g.net))
 }
 metric('comparison','All priced flags, before deduction',pct(z.gross),color(z.gross))
 metric('funnel','Public pair observations',val(d.rows))
 metric('funnel','Twelve checks complete',val(d.complete))
 metric('funnel','Vetoed among complete',val(d.vetoed))
 metric('funnel','Public flags',val(v.total))
 metric('funnel','Tested both directions',val(v.supported))
 metric('funnel','Single-tick spread among tested',val(d.one_tick_books))
 metric('funnel','Stated minimum above $0.82',z.above+' / '+z.count,z.above?'warn':'')
 metric('funnel','Minimum within budget / unknown',z.within+' / '+z.no_minimum)
 $('precision').textContent=interval==null?'Volume precision check unavailable.':interval+' additional case'+(interval===1?'':'s')+' may be uncertain if printed volumes vary by one unit of their last decimal place.'
 $('missing').textContent='The minimum assumes one dollar per unit of the quote currency. Other trade and account rules still apply. '+'Missing later prices · '+z.missing
}
function showGroup(reset=true){
 const group=$('group').value,mode=$('scenario').value,p=d.cohorts[group][mode]
 $('figs').replaceChildren()
 card('figs','Selected',val(p.total),words(p.assets,'asset')+' across '+words(p.times,'start'))
 card('figs',group==='nines'?'Gained approval':'Lost approval',p.changed+' / '+p.resolved,p.resolved?rate(p.fraction)+' of resolved cases':'None resolved',p.changed?'warn':'')
 card('figs','Unresolved',val(p.total-p.resolved),p.states.unsupported+' unsupported, '+p.states.ambiguous+' ambiguous')
 card('figs','Changed ballots',parts(p.any_vote_change_min,p.any_vote_change_max),'At least one individual check changed')
 const tl=$('timeline');tl.replaceChildren()
 const slots=Array.from({length:d.n},(_,i)=>i)
 if(reset)slot=slots.find(i=>p.by_slot[i].changed)??slots.find(i=>p.by_slot[i].resolved)??slots.find(i=>p.by_slot[i].total)??0
 for(const j of slots){
  const v=p.by_slot[j],miss=!d.observed.includes(j)
  const kind=miss?'off':v.changed?'bad':v.total>v.resolved?'gap':v.total?'good':''
  const o=el('button',String(j+1),'cell '+kind)
  o.type='button'
  o.title=when(data.start+j*1200)+' UTC · '+(miss?'No snapshot':words(v.total,'case')+', '+words(v.changed,'switch','switches')+', '+(v.total-v.resolved)+' unresolved')
  o.setAttribute('aria-label','Start '+(j+1)+' · '+o.title)
  o.onclick=()=>{slot=j;showSlot()}
  tl.append(o)
 }
 $('denom').textContent=p.total?'Across all selected cases, including unresolved ones, the possible proportion switching is '+range(p.lower,p.upper)+'. '+(p.resolved_times?'Giving equal weight to each start with a resolved case gives '+rate(p.equal_time)+'. ':'')+'The largest confirmed or possible score change in one direction was '+p.largest_score_change+'.':'No cases in this selection.'
 showSlot()
}
function showSlot(){
 const g=$('group').value,m=$('scenario').value
 const v=d.cohorts[g][m].by_slot[slot],missing=!d.observed.includes(slot)
 Array.from($('timeline').children).forEach((o,j)=>o.setAttribute('aria-pressed',String(j===slot)))
 $('clockdetail').textContent='Start '+(slot+1)+' · '+when(data.start+slot*1200)+' UTC · '+(missing?'No fresh snapshot.':words(v.total,'case')+', '+words(v.changed,'switch','switches')+', '+(v.total-v.resolved)+' unresolved. Select another start to inspect it.')
 shows=items.filter(r=>r.slot===slot&&matches(r,g))
 shows.sort((a,b)=>Number(switchSeen(state(b,m)))-Number(switchSeen(state(a,m)))||a.symbol.localeCompare(b.symbol))
 $('choice').replaceChildren()
 if(!shows.length)option('choice','','No matching coin')
 shows.forEach((r,i)=>option('choice',i,r.base+' / '+r.quote+' · '+r.yes+'/12'))
 index=0;inspect()
}
function votes(r,m){
 const group=$('votes');group.replaceChildren()
 function line(col,cls='',styles=[]){
  const x=el('div','','vrow '+cls)
  col.forEach((v,i)=>x.append(el('div',v,styles[i]||'')))
  group.append(x)
 }
 line(['Check','Tick down','At signal','Tick up'],'head')
 let a=r.case?.[m],paths=a?.paths??[]
 function one(i,z){
  const v=new Set(paths.map(p=>p[z][i]));return v.size>1?'?':(Array.from(v)[0]??'—')
 }
 function cell(x){return x==='1'?'YES':x==='0'?'NO':x}
 names.forEach((name,i)=>{
  const sets=[one(i,0),r.mask[i],one(i,1)]
  const styles=sets.map((u,j)=>'ballot '+(u==='1'?'up':u==='0'?'down':u==='?'?'warn':'muted')+(j===1?' fixed':['1','0'].includes(u)&&u!==sets[1]?' flip':''))
  line([name,...sets.map(cell)],'',['',...styles])
 })
 const total=x=>x?.length?parts(x[0],x.at(-1)):'—'
 line(['YES count',total(a?.down),r.yes,total(a?.up)],'total')
}
function inspect(){
 const r=shows[index],m=$('scenario').value
 $('prev').disabled=!r||index===0;$('next').disabled=!r||index+1>=shows.length
 $('inspector').hidden=!r;$('grade').hidden=!r;$('choice').disabled=!r
 $('choice').selectedIndex=r?index:0
 $('name').textContent=r?r.base+' / '+r.quote:'No matches at this start'
 if(!r){$('message').textContent='Change the filter or pick a numbered start with matching observations.';return}
 const s=state(r,m)
 $('grade').textContent=labels[s]
 $('message').textContent='Start '+(slot+1)+' · '+time(r.decision,true)+' UTC · '+r.yes+' of 12 YES. '+(s==='unsupported'?'Original votes only. '+(data.reasons[r.excluded]??'A comparison input is missing or inconsistent.'):s==='ambiguous'?'Plausible rounding choices give different answers.':switchSeen(s)?(r.passed?'One tick could remove this flag.':'One tick could create a flag.'):'Neither direction switches the result.')
 votes(r,m)
 $('amounts').replaceChildren();$('marks').replaceChildren()
 metric('amounts','Last price',val(r.price)+' '+r.quote)
 metric('amounts','One tick',r.case?val(Number(r.case.step))+' · '+fmt(r.case.tick_bps,2)+' bp':'Unverified')
 metric('amounts','Quoted bid / ask',val(r.bid)+' / '+val(r.ask))
 metric('amounts','Minimum order value',r.minimum==null?'Unknown':val(r.minimum)+' '+r.quote,r.minimum>.82?'warn':'')
 $('note').textContent=r.case?r.case.in_book+' of 2 new prices met the spread condition. One basis point (bp) is 0.01%.':'The original price is kept even when the tick comparison is unavailable.'
 const p=r.later
 metric('marks','Bid after signal',p?val(p.bid)+' at '+time(p.at,true):'Missing')
 metric('marks','Before the deduction',pct(p?.gross),color(p?.gross))
 metric('marks','After the deduction',pct(p?.net),color(p?.net))
 const q=r.level
 if(q){
   if(q.flat_or_better!=null){
     metric('marks','Bid to recover the modeled cost',q.flat_or_better+' '+r.quote)
     if(q.positive!==q.flat_or_better)metric('marks','First bid with a gain',q.positive+' '+r.quote)
     if(q.margin_ticks!=null)metric('marks','Later bid vs. recovery price',q.margin_ticks===0?'At the threshold':words(Math.abs(q.margin_ticks),'tick')+(q.margin_ticks<0?' below':' above'),color(q.margin_ticks))
   }
   metric('marks','Illustrative change on $0.82',q.example_label??'Unpriced',color(q.example_cents))
   const size=r.minimum==null?'The minimum was unavailable.':r.minimum>.82?'The listed minimum exceeds $0.82.':'The stated minimum alone cannot confirm a fill.'
   $('marks').append(el('p',size+' The example assumes one dollar per quote unit. It does not check other exchange rules.','note'))
 }
}
function timingPanel(){
 const t=timing.results.all,p=t.difference.mean,keys=Object.keys(timing.candidates)
 $('introDelay').textContent='Take one flag per start by vote count, then turnover and symbol. Compare the original ask with the first eligible ask 60–150 seconds later. Both use the same bid 900–990 seconds after the signal and one 0.20% deduction. '+words(keys.length-t.picks,'start')+' had no selection, including '+words(keys.filter(k=>timing.candidates[k]==null).length,'missing snapshot')+'.'
 card('timeCards','Both prices usable',t.matched+' / '+t.picks,words(t.paired_coins,'distinct matched asset'))
 card('timeCards','Original ask',pct(t.first.mean),t.first.positive+' positive, '+t.first.ties+' flat',color(t.first.mean))
 card('timeCards','Later ask',pct(t.later.mean),t.later.positive+' positive, '+t.later.ties+' flat',color(t.later.mean))
 card('timeCards','Later minus original',point(p),'Mean gap in percentage points',color(p))
 metric('splitDelay','Midpoint effect',point(explain.mean_mid),color(explain.mean_mid))
 metric('splitDelay','Spread effect',point(explain.mean_spread),color(explain.mean_spread))
 metric('splitDelay','Giving each coin equal weight',point(explain.equal_asset_mean))
 metric('splitDelay','Median gap',point(t.median))
 const drop=Object.values(timing.results.excluding).map(o=>o.mean).filter(x=>x!=null)
 metric('splitDelay','Omitting one coin',drop.length?point(Math.min(...drop))+' to '+point(Math.max(...drop)):'—')
 metric('splitDelay','Positive to flat or negative',parts(...explain.lost))
 metric('splitDelay','Flat or negative to positive',parts(...explain.gained))
 $('costDelay').textContent=t.size.above+' of '+t.picks+' chosen pairs had a stated minimum above $0.82. '+t.size.unknown+' lacked a minimum. The last two counts allow for missing marks where the direction is possible. No missing value was averaged.'
 const v=timing.rows.find(x=>x.difference!=null)||timing.rows[0]
 for(const k of keys){
  const a=timing.candidates[k]
  option('lead',k,'#'+(Number(k)+1)+' · '+time(data.start+Number(k)*1200)+' · '+(a?.length?a[0].symbol:a?'No flag':'No snapshot'))
 }
 $('lead').value=v?String(v.slot):'0';lead()
}
function lead(){
 const j=Number($('lead').value),r=timing.rows.find(x=>x.slot===j)
 $('leadDetails').replaceChildren()
 if(!r){$('leadMeta').textContent='No selection. This start contributes no measured change.';return}
 const t=r.decision
 metric('leadDetails','Choice from '+words(timing.candidates[j].length,'flag'),r.symbol+' · '+r.yes+'/12')
 metric('leadDetails','First ask',val(r.ask)+' at '+time(r.at,true))
 const info=v=>v.value==null?'Missing':val(v.value)+' at +'+fmt(v.at-t,1)+'s'
 metric('leadDetails','Later ask',info(r.delay));metric('leadDetails','Common end bid',info(r.sale))
 metric('leadDetails','Original / later return',pct(r.original?.net)+' / '+pct(r.delayed?.net))
 metric('leadDetails','Difference',point(r.difference),color(r.difference))
 $('leadMeta').textContent='Signal received '+time(t,true)+' UTC. '+(r.difference==null?'One or more prices were absent, so there is no paired difference.':'The observed market times cover '+fmt(r.original_span,1)+' seconds from the original ask and '+fmt(r.delayed_span,1)+' seconds from the later ask.')
}
$('prev').onclick=()=>{if(index>0){index--;inspect()}}
$('next').onclick=()=>{if(index+1<shows.length){index++;inspect()}}
$('choice').onchange=()=>{index=Number($('choice').value);inspect()}
$('lead').onchange=lead
$('group').onchange=()=>showGroup()
$('scenario').onchange=()=>showGroup(false)
$('reset').onclick=()=>{$('group').value='flags';$('scenario').value='linked';showGroup()}
header();showGroup();timingPanel()
