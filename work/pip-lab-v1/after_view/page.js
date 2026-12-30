'use strict';
const $=id=>document.getElementById(id), data=JSON.parse($('evidence').textContent)
const n=x=>new Intl.NumberFormat('en-US').format(x||0), sum=(d,keys)=>keys.split(' ').reduce((a,b)=>a+(d[b]||0),0)
const choice=id=>$(id).selectedOptions[0].textContent
const row=(label,num,cls='')=>`<div class="row"><span>${label}</span><b class="${cls}">${n(num)}</b></div>`
const rows=(d,opts)=>Object.entries(opts).map(([k,label])=>row(label,d[k])).join('')
const count=(x,total)=>`<strong>${n(x)}</strong> / ${n(total)}`
const bar=(parts,total)=>`<div class="bar" aria-hidden="true">${parts.map(([v,c])=>`<i class="${c}" style="width:${total?100*(v||0)/total:0}%"></i>`).join('')}</div>`
const item=(name,x,clr)=>`<div class="item"><span><i class="${clr}"></i>${name}</span><b>${n(x)}</b></div>`
const modes={none:'No new deposit',target:'4.60¢ tied up for one account',both:'9.13¢ tied up for two accounts'}
const issue={tied_anchor:'Tie at entry',anchor_history:'Entry history unclear',absent:'No later review',tied_later:'Tie at follow-up',cycle:'Time order unclear',later_history:'Later history unclear'}
const bands={below:'Fell',zero:'Flat',small:'Up less than 0.7%',p07:'0.7% to under 2%',p2:'2% to under 5%',p5:'5% to under 10%',p10:'10% or higher'}
function update(){
 const fresh=$('set').value==='fresh', name=fresh?'New periods':'Discovery'
 const set=fresh?data.fresh.total:data.discovery.result, miss=fresh?data.fresh.missing:[], periods=fresh?data.n:1
 const sel=$('subset').value,delay=$('delay').value,setup=$('setup').value
 const interval=fresh?(data.n===3?'03:30–12:30':'03:30–21:30'):'00:30–03:30'
 $('dates').textContent=interval+' UTC · '+(periods-miss.length)+' of '+periods+' periods'
 const note=miss.length?'Missing period'+(miss.length>1?'s ':' ')+miss.join(', ')+'. ':'' 
 $('selection').textContent=note+modes[setup]+'. '+(fresh?'Discovery stays separate.':'These observations prompted the study.')
 if(!set){
  $('story').innerHTML='<div class="card unavailable"><h2>No released periods</h2><p>The selected study has no measurements. Discovery remains separate.</p></div>'
  $('trace').textContent='There are no observations to compare.';$('detailCount').textContent=''
  $('announcer').textContent=name+' has no measured periods.'
  return
 }
 const h=set[delay], g=h[sel], s=g[setup], gain=s.gain, ex=s.exact
 const a=set.approvals, np=set.pools, total=sel==='all'?a:sel==='first'?np:a-np
 const paired=g.match.paired||0, exact=sum(ex,'over low'), positive=ex.over||0, prices=sum(g.chart,Object.keys(bands).join(' '))
 const rose=sum(g.chart,'p07 p2 p5 p10'), screen=s.input.screen||0
 const caption=!total?'No approvals in this selection':!exact?'The sale value is unknown':!positive?'No minimum cleared costs':positive===1?'One minimum cleared costs':'Some minimums cleared costs'
 const other=total-exact
 const text=!total?'A zero here gives us no evidence about a possible return.':!exact?'The saved quotes do not establish what a sale of the original quantity would have returned after costs.':!positive?'These quoted minimums did not exceed the full cost. The actual outcome remains unknown.':'The quoted minimum exceeded the full modeled cost in '+n(positive)+' of '+n(exact)+' comparable cases. No sale is implied.'
 const unmatched=total-paired, full=h.all.match.paired||0, outside=sum(g.chart_time,'outside')
 $('announcer').textContent=[name,choice('delay'),choice('subset'),choice('setup'),caption,n(total)+' approvals, '+n(exact)+' comparable.'].join('. ')
 $('story').innerHTML=`
 <div class="storyGrid">
  <article class="card hero">
   <div class="eyebrow mint">Original quantity · after costs</div>
   <div class="big" id="answer">${exact?count(positive,exact):'<strong>—</strong> <span>No comparison</span>'}</div>
   <h2>${caption}</h2><p>${text}</p>
   ${bar([[positive,'good'],[ex.low,'short'],[other,'unknown']],total)}
   ${item('Above costs',positive,'good')}${item('At or below costs',ex.low,'short')}${item('No exact comparison',other,'unknown')}
  </article>
  <article class="card steps"><div class="eyebrow">Selected approvals</div>
   <div class="big"><strong>${n(total)}</strong><span> of ${n(a)} approvals</span></div>
   <p>${n(a)} approvals across ${n(set.entries)} retained reviews in the selected period${periods===1?'':'s'}.</p>
   ${row('Opening checks passed',screen)}${row('Later review matched',paired)}${row('Same token quantity quoted',g.quantity.same)}${row('All checks including token units',exact,'mint')}
   <small>Rows can overlap. Only the last row meets the full comparison rules.</small>
  </article>
 </div>
 <div class="storyGrid">
  <article class="card"><div class="eyebrow pale">Chart moves</div><h2>Up at least 0.7%</h2>
   <div class="mid">${prices?count(rose,prices):'No valid prices'}</div>
   <p>${n(total-prices)} of ${n(total)} selected approvals lacked a chart comparison.</p>
   ${bar([[gain.over,'good'],[gain.low,'short'],[gain.unmatched,'unknown']],rose)}
   ${item('Rose and cleared costs',gain.over,'good')}${item('Rose but minimum fell short or tied',gain.low,'short')}${item('Rose without an exact comparison',gain.unmatched,'unknown')}
  </article>
  <article class="card"><div class="eyebrow pale">All approvals · both first and repeat</div><h2>How often did prices overlap?</h2>
   <div class="mid">${full?count(h.endpoints,full):'No matched reviews'}</div>
   <p>Distinct later reviews per period / all matched approvals.</p>
   <div class="gap"></div>${row('First approvals in each pool',np)}${row('Repeat approvals',a-np)}${row('Most approvals sharing one later review',h.largest)}
   <small>Each period counts separately. These observations can overlap.</small>
  </article>
 </div>`
 $('detailCount').textContent=n(total)+' selected · '+choice('delay')
 const q=g.quantity, scales=g.decimals
 const block=(title,inside,info)=>`<details><summary>${title}</summary><div class="lines">${inside}<p>${info}</p></div></details>`
 $('trace').innerHTML=
 block('Purchase checks',rows(s.input,{unpriced:'No entry quote',outside:'Outside proposal range',different:'Another amount required',cost:'Above 82¢ including costs',ceiling:'Best opening price still too low',return:'Below the 95% test',stop:'Opening stop reached',screen:'Passed the screen'}),'A different amount requires a new quote. The opening test uses the initial review alone.')+
 block('Missing follow-ups · '+n(unmatched),rows(g.match,issue)+row('Matched',paired),'First and repeat approvals use the same matching rules.')+
 block('Sale quantities',rows(q,{same:'Same quantity',partial:'Smaller quantity',more:'More units required',anchor_quote:'Missing entry quote',later_quote:'Missing later quote',unordered:'Request too early',scale:'Decimal counts disagree',unavailable:'No matched review'})+row('Among measured lots, missing decimals',scales.missing)+row('Sale request outside delay',g.sale_time.outside),'A larger sale would require units the model never bought. Missing decimals exclude an exact comparison.')+
 block('Minimums with unsold units',row('Smaller sale above full cost',s.matched_lots.partial_over)+row('Smaller sale at or below full cost',s.matched_lots.partial_low)+row('Smaller sale without opening clearance',s.matched_lots.partial_unavailable),'These cases are separate. We count the entire purchase cost against the smaller sale. Any remaining tokens have no assigned sale value.')+
 block('Chart changes',rows(g.chart,bands)+row('Unavailable chart change',total-prices)+row('Valid readings outside delay',outside),'A chart change uses marked prices. There is no guarantee that you could have traded at those prices.')+
 block('Review coverage',row('Reviews inside study periods',set.entries)+row('Including the additional hour per period',set.retained)+row('Matched pools counted by period',h.distinct),'The extra hour includes reviews used to follow earlier approvals. Adjacent periods may reuse reviews. Pool and endpoint counts cover all approvals for this delay.')
}
function calc(){
 const cents=Number($('size').value), change=cents*7, costs=600, diff=change-costs, value=(v)=>Math.abs(v/1000).toFixed(3)+'¢'
 $('lot').value=cents+'¢'
 $('size').setAttribute('aria-valuetext',cents+' cents')
 $('calc').innerHTML=`<div class="row"><span>Chart gain</span><b>+${value(change)}</b></div><div class="row"><span>Two fee allowances</span><b>−${value(costs)}</b></div><div class="row"><span>After those fees</span><b class="amber">−${value(diff)}</b></div><p>At this size, the two fees alone require a rise of about ${(60/cents).toFixed(3)}% to break even.</p>`
}
if(data.mode!=='published'){$('fixture').hidden=false;$('archive').textContent='Test data'}
$('edition').textContent='28 Dec 2026'
if(data.n){$('set').add(new Option('New periods · '+data.n,'fresh'));$('set').value='fresh'}else{$('set').disabled=true}
for(const id of ['set','setup','delay','subset'])$(id).addEventListener('change',update)
$('size').addEventListener('input',calc)
for(const r of data.links){
 const a=document.createElement('a');a.href='../../work/pip-lab-v1/'+r.path;a.textContent=r.label;a.title='SHA-256 '+r.sha
 a.target='_blank';a.rel='noopener noreferrer';$('refs').append(a)
}
if(!data.links.length)$('refs').textContent='The display test has no published sources.'
update();calc()
