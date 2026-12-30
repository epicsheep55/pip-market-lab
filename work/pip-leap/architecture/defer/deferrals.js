'use strict'
const el=id=>document.getElementById(id)
const data=JSON.parse(el('data').textContent)
const num=n=>n.toLocaleString('en-US')
const qty=(n,s,p=s+'s')=>num(n)+' '+(n===1?s:p)
const rate=(n,d)=>d>0?(n*100/d).toFixed(1)+'%':'No sample'
const show=(id,text)=>el(id).textContent=text
const time=n=>new Date(n*1000).toLocaleString('en-GB',{timeZone:'UTC',hourCycle:'h23',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'})
const note=data.blocks.map(r=>time(r.span[0])+' – '+time(r.span[1])+' UTC')
const joined=data.blocks.length===2
if(joined)el('period').add(new Option('Both periods','all'))
for(const row of data.blocks)el('period').add(new Option('Period '+row.key.toUpperCase(),row.key))
let policy='two'
function results(){
 const key=el('period').value
 const index=data.blocks.findIndex(b=>b.key===key)
 const all=key==='all'
 const stats=all?data.overall:data.blocks[index].stats
 const active=stats[policy],a=active?.count||{n:0,both:0,details:{}}
 const loss=stats.both-a.both
 const d=a.details
 const n=k=>d[k]||0
 const story=stats.two.count
 show('periodNote',all?note.join('   ·   '):note[index]+(index===0?'   ·   Exploratory':'   ·   Later period'))
 show('intro',story.both?'A failed quote can recover quickly. Even after two similar failures, skipping the next check would have hidden '+qty(story.both,'buy and sell price pair')+' across '+qty(story.n,'skipped review')+'.':'In this sample the two-failure rule would have missed no complete pairs. That alone cannot establish a faster or more profitable strategy.')
 for(const b of document.querySelectorAll('[data-tag]'))b.setAttribute('aria-pressed',b.dataset.tag===policy?'true':'false')
 show('delayed',num(a.n))
 show('denom',rate(a.n,stats.attempts)+' of '+qty(stats.attempts,'attempt'))
 show('lost',num(a.both))
 show('paired',rate(a.both,stats.both)+' of '+qty(stats.both,'pair'))
 show('kept',num(loss))
 show('preserve',qty(stats.attempts-a.n,'review')+' still run')
 show('scope',qty(stats.reviews,'review')+' in scope. '+num(stats.skipped)+' already skipped the price request due to safety or a missing verified sale. We used the remaining '+qty(stats.attempts,'attempt')+'.')
 show('validation',qty(stats.invalid,'attempt')+' with incomplete matching inputs, including '+num(stats.unconfirmed_amounts)+' without a verified size. These stay in the baseline. Two independent calculations agreed on the exact decisions. The offline kit checks the totals and includes synthetic cases. It omits the original event log.')
 el('chart').hidden=!a.n
 if(a.n){
  const group=active.matches
  const series=[
   ['Buy still blocked',a.continued,'b'],
   ['Other incomplete result',a.other,'e'],
   ['Two prices, impact too high',n('full_impact'),'c'],
   ['Two prices, costs too high',n('cost'),'d'],
   ['Two prices, route check passed',n('accepted'),'a'],
   ['Two prices, other result',n('other_complete'),'e']]
  show('tokens',all?qty(a.tokens,'token appearance')+' across periods':qty(a.tokens,'distinct token'))
  el('bar').replaceChildren()
  el('legend').replaceChildren()
  for(const [label,total,color]of series){
   const bar=document.createElement('span'),item=document.createElement('div')
   bar.style.width=total*100/a.n+'%'
   item.style.setProperty('--color','var(--'+color+')')
   bar.style.background='var(--'+color+')'
   const k=document.createElement('dt'),v=document.createElement('dd')
   k.textContent=label
   v.textContent=num(total)
   item.append(k,v)
   el('bar').append(bar)
   el('legend').append(item)
  }
  show('meaning',num(active.without_largest)+' skips remain after excluding the most frequently skipped coin '+(all?'in each period. Each coin counts once per period.':'in this period.'))
  show('matched','Of '+qty(stats.matched,'attempt')+' with market strength, the shortcut would skip '+num(group.n)+' and lose '+num(group.both)+' of '+qty(stats.matched_both,'complete pair')+'.')
 }
 const ever=(data.overall[policy]?.count.both||0)>0
 show('verdict',!active?'The current schedule keeps every available pair.':a.both?'Keep checking. This shortcut loses evidence.':ever?'No pair lost here. This shortcut still loses prices in the other period.':'We need another sample before changing the schedule.')
}
for(const b of document.querySelectorAll('[data-tag]'))b.addEventListener('click',()=>{policy=b.dataset.tag;results()})
el('period').addEventListener('change',results)
results()
