'use strict'
const $=key=>document.getElementById(key),d=JSON.parse($('payload').textContent)
const fmt=(x,n=3)=>x==null?'—':x.toLocaleString('en-US',{minimumFractionDigits:n,maximumFractionDigits:n})
const amount=x=>x==null?'—':x.toLocaleString('en-US',{maximumFractionDigits:13})
const pct=x=>x==null?'—':(x>0?'+':'')+fmt(x)+'%'
const cls=x=>x==null||x===0?'':x>0?'up':'down'
const unit=(n,s)=>n+' '+s+(n===1?'':'s')
function node(tag,text,style=''){
 const v=document.createElement(tag);v.textContent=text;v.className=style;return v
}
function status(){
 const r=d.cash
 $('mode').textContent=d.run
 $('date').textContent=d.period
 $('mean').textContent=pct(r.net);$('mean').className=cls(r.net)
 $('starts').textContent=r.starts+' of '+unit(d.n,'start')+' had priced picks'
 $('picks').textContent=r.selected
 $('priced').textContent=r.paired+' priced · '+unit(r.assets,'distinct pair')
 $('positive').textContent=r.above+' / '+r.paired
 $('admitted').textContent=d.within+' / '+r.selected
 $('minNote').textContent=d.above+' above the limit · '+d.unknown+' unknown'
 $('lead').textContent=d.takeaway
 $('directory').href=d.directory
 $('count').append(node('strong',d.runCount+' / 128'),node('span',' sessions at that check'))

 $('workline').replaceChildren(node('b',unit(d.work.pending,'task')+' awaiting a reply'),node('span',d.work.waiting+' with no reply due · '+d.work.outside+' outside this assignment count.'))
 $('workcheck').textContent='Earlier reports collected '+d.work.time+'. This is a saved count. Specialists can finish before a session is counted.'
 for(const row of d.work.history){
    const item=node('div',undefined,'checkpoint')
    item.append(node('span',row.time),node('b',row.pending+(row.pending===1?' reply':' replies')+' outstanding'),node('small',row.total==null?'No session count':row.total+' running at '+row.sampled))
    $('timeline').append(item)
 }
 const recent=d.sessions[0]
 $('directors').textContent=unit(recent.director,'director')
 $('leaders').textContent=unit(recent.leads,'lead')
 $('specialists').textContent=unit(recent.specialists,'specialist')
 for(const s of d.sessions){
    const row=node('div',null,'census')
    const meter=node('meter')
    meter.min=0;meter.max=128;meter.value=s.total
    meter.setAttribute('aria-label',s.clock+' · '+s.total+' sessions')
    row.append(node('span',s.clock),meter,node('b',s.total+' / 128'))
    $('sessionHistory').append(row)
 }
 $('receipt').textContent=d.handovers
 const handed=d.teams.reduce((v,x)=>v+x.complete,0)
 const contributed=d.teams.reduce((v,x)=>v+x.contributors,0)
 $('closed').replaceChildren(node('b',handed+' reports from '+contributed+' specialists'),node('span','Verified in rounds '+d.lastPair+'. Pick a team to read its briefing.'))
 $('stamp').textContent='Report saved '+d.published
 const age=Math.floor((Date.now()-Date.parse(d.snapshot))/60000)
 $('statusage').textContent='Saved snapshot · '+(age<0||!Number.isSafeInteger(age)?'Check the date below':age===0?'Checked within the last minute':age<60?unit(age,'minute')+' old when opened':age<1440?unit(Math.floor(age/60),'hour')+' old when opened':unit(Math.floor(age/1440),'day')+' old when opened')
 $('crewNote').textContent='Roster checked '+d.checked+'. Running sessions included waits. The 12 market voters are a separate system.'
 $('action').textContent=d.signalNote
 $('pair').textContent=d.tenth; $('census').textContent=d.market_limits
}
let activeTeam
function paintBriefing(){
 const series=d.dispatches
 if(!series.length)return
 const message=series[Number($('which').value)||0],t=activeTeam
 $('via').textContent=t.title+' lead → Director → Desk'
 const parent=$('brief'),[title,what,warning,task,context]=message.reports[t.key]
 parent.replaceChildren(node('h3',title),node('p',what))
 const pair=node('div','','columns')
 for(const [caption,line] of [['What limits this result',warning],['Assignment from the lead',task]]){
    const box=node('div')
    box.append(node('strong',caption),node('p',line))
    pair.append(box)
 }
 parent.append(pair,node('small',context+' · '+message.credit))
 $('dispatch').hidden=false
}
for(const [j,b]of d.dispatches.entries()){
 const opt=node('option',b.name)
 opt.value=String(j)
 $('which').append(opt)
}
$('which').onchange=paintBriefing
function choose(t){
 activeTeam=t
 paintBriefing()
 Array.from($('teams').children).forEach(x=>x.setAttribute('aria-pressed',String(x.dataset.key===t.key)))
 $('focus').replaceChildren(node('b',t.title),node('span',t.note),node('small',t.pending+' replies outstanding · '+t.waiting+' with no reply due · '+t.outside+' outside this count'),node('small','Rounds '+d.lastPair+' · '+(t.handoff?t.complete+' reports from '+t.contributors+' specialists · Handed in '+t.handoff+' Israel time':'No specialist report from this team in these rounds.')))
}
function teams(){
 for(const t of d.teams){
  const v=node('button',t.title)
  v.append(node('small',t.members===t.outside?'No specialists listed':t.pending+' of '+(t.members-t.outside)+' pending'))
  v.dataset.key=t.key;v.onclick=()=>choose(t);$('teams').append(v)
 }
 choose(d.teams[0])
}
let page=0,filtered=[]
const limit=6
function strip(){
 const v=$('strip');v.replaceChildren()
 const slots=d.slots.map((stamp,j)=>{
   const marks=filtered.filter(x=>x.slot===j&&x.net!=null)
   return marks.length?marks.reduce((s,x)=>s+x.net,0)/marks.length:null
 })
 const span=Math.max(.000001,...slots.filter(x=>x!=null).map(Math.abs))
 slots.forEach((q,j)=>{
   const z=node('i','','empty')
   const tag=d.coverage.tags[j]
   const missing=tag==='no_start'||filtered.some(x=>x.slot===j&&x.net==null)
   const desc=d.slots[j]+' · '+(q==null?(tag==='no_start'?'Missing initial snapshot':missing?'Missing later price':'No pick for filter'):pct(q))
   z.setAttribute('role','img');z.setAttribute('aria-label',desc);z.title=desc
   if(q!=null){
     const bar=node('span','')
     z.className=cls(q)||'flat'
     bar.style.height=Math.max(2,Math.abs(q)/span*49)+'%'
     bar.style[q<0?'top':'bottom']='50%'
     z.append(bar)
   }else{
     z.textContent=missing?'×':'–'
     if(missing)z.classList.add('missing')
   }
   v.append(z)
 })
}
function paint(){
 const off=page*limit,active=filtered.slice(off,off+limit)
 const headers=Array.from(document.querySelectorAll('th')).map(x=>x.textContent)
 const rows=$('coinRows');rows.replaceChildren()
 for(const r of active){
  const tr=node('tr','')
  const cells=[d.slots[r.slot],r.asset.slice(0,-r.quote.length)+' / '+r.quote,r.yes+'/12',amount(r.ask),amount(r.later_bid),r.net==null?'Unpriced':pct(r.net),r.minimum==null?'Unknown':amount(r.minimum)+' '+r.quote]
  cells.forEach((txt,i)=>{
    const td=node('td',txt,i===5?cls(r.net):i===6&&r.minimum>.82?'warn':'')
    td.dataset.label=headers[i];tr.append(td)
  })
  rows.append(tr)
 }
 $('prev').disabled=page===0;$('next').disabled=off+limit>=filtered.length
 $('page').textContent=active.length?(off+1)+'–'+(off+active.length)+' of '+filtered.length:'No selected coins'
}
function select(){
 filtered=d.rows.filter(x=>$('pick').value==='all'||$('pick').value===x.asset)
 page=0;strip();paint()
}
for(const asset of Array.from(new Set(d.rows.map(x=>x.asset))).sort()){
 const o=node('option',asset);o.value=asset;$('pick').append(o)
}
$('prev').onclick=()=>{if(page>0){page--;paint()}}
$('next').onclick=()=>{if((page+1)*limit<filtered.length){page++;paint()}}
$('pick').onchange=select
status();teams();select()

function showReadiness(){
 if(!d.readiness)return
 const s=$('block'),data=d.readiness
 $('historyPreview').hidden=false
 for(const [j,row]of data.blocks.entries())s.add(new Option(row.window,j))
 s.value=String(data.blocks.length-1)
 const order=[['rug','Rug checks clear'],['migrated','Migration confirmed'],['macro','Market trend in range'],['chart','Entry chart ready'],['holder','Holder checks clear'],['two_plus','Two other signals present']]
 const num=n=>Number(n||0).toLocaleString('en-US')
 const count=(n,s)=>num(n)+' '+s+(n===1?'':'s')
 function draw(){
  const record=data.blocks[Number(s.value)],t=record.stats,v=t.whole,n=v.reviews||0
  const g=$('gates')
  g.replaceChildren(node('small','Reviews still in the count after each check'))
  for(const [key,title]of order){
    const count=v['through_'+key]||0
    const row=node('div',undefined,'gateRow'),line=node('div',undefined,'gLine')
    line.append(node('span',title),node('b',num(count)))
    const track=node('div',undefined,'gTrack'),i=node('i')
    i.style.width=(n?100*count/n:0)+'%'
    track.append(i)
    row.append(line,track)
    g.append(row)
  }
  const c=$('case')
  c.replaceChildren(node('strong',num(v.through_two_plus)+' of '+count(n,'review')),node('b','All six public conditions together'))
  if(n){
    c.append(node('p',count(t.mints,'distinct token')+'. '+num(t.funnel_mints.two_plus)+' had at least one review with all six conditions. This counts data only. No wallet approval follows.'))
    c.append(node('p',num(t.eligible_pools)+' of '+count(t.pools,'pool')+' had enough holder data to check the trend at least once.'+
     (t.timing_seconds?' Median wait from first sighting was '+(t.timing_seconds[1]/60).toFixed(1)+' minutes.':'')))
  }else{c.append(node('p','No verified reference rows for this window.'))}
  const foot=$('rulesNote')
  foot.replaceChildren(node('p','The last check looks for at least two signals among Smart Money, Volume Flow, price strength and pool stability. Each step keeps only reviews that passed every earlier step. Because checks can overlap, changing their order could change how much each removes.'))
  foot.append(node('small',count(record.omitted,'record')+' excluded · '+count(record.read_issues,'file issue')+', including lines with unknown times. The same token can appear repeatedly.'))
  const links=node('div',undefined,'gLinks')
  for(const [k,text]of [['Conditions.csv','Review counts ↓'],['Method.md','Method'],['SHA256SUMS.txt','File checksums']]){
    const a=node('a',text);a.href=data.base+k;links.append(a)
  }
  const route=record.route
  if(route){
    const extra=node('div',undefined,'routeNote')
    extra.append(node('b','Market strength · same public reviews'))
    const unmatched=route.yes-route.impact-route.cost-route.unsupported-route.accepted
    if(route.yes){
      extra.append(node('p','Among '+count(route.yes,'review')+' that met the six conditions, '+num(route.impact)+' flagged price impact, '+num(route.cost)+' failed the immediate cost check and '+num(route.unsupported)+' had unsupported routes without a separate impact flag. '+num(unmatched)+' had other or incomplete evidence.'))
      extra.append(node('p',num(route.accepted)+' had a complete price and a favorable Risk Gate vote. Of '+count(route.eligible,'observation')+' at least 30 minutes apart per token, '+num(route.seen)+' had a later price and '+num(route.moved)+' rose before costs.'))
    }else{extra.append(node('p','No public reviews met all six conditions.'))}
    const jump=node('a','See what blocked each group ↗')
    jump.href=route.link
    extra.append(jump);foot.append(extra)
  }
  const r=record.risk
  if(r){
   const box=node('div',undefined,'riskNote')
   box.append(node('b','Original votes · separate check'))
   if(n){
    box.append(node('p',num(r.clear)+' of '+count(n,'review')+' earned at least seven of the nine original market votes, including both risk approvals. The three wallet votes were off. The market strength test above uses different signals.'))
    box.append(node('p','Both risk checks declined '+count(r.both,'review')+'. Across all reviews, the market check flagged a trend limit '+count(r.market,'time')+'. '+(route?num(route.skip)+' quotes were explicitly skipped before pricing.':'A skipped quote can follow an earlier rejection.')))
   }else{box.append(node('p','No verified rows to compare.'))}
   const a=node('a','Explore risk decisions ↗')
   a.href=r.link
   box.append(a)
   foot.append(box)
  }
  foot.append(links)
 }
 s.onchange=draw
 draw()
}
showReadiness()
function overview(){
 const a=d.amounts,r=a?.stats
 $('deskSaved').textContent='Saved '+d.published
 $('savedMode').textContent=d.watchOnly?'Swaps off':'Unverified'
 if(!r)return
 const n=x=>x.toLocaleString('en-US')
 const windowNames=d.readiness.blocks.map(b=>b.window)
 const period=windowNames[0].split(' – ')[0]+' – '+windowNames.at(-1).split(' – ').at(-1)
 $('summarySol').hidden=false
 $('scopeSol').textContent=period+' Israel time'
 const extra=r.aligned-r.accepted-r.impact-r.cost
 const gate=r.accepted?n(r.accepted)+' had both prices and passed Risk Gate. ':'None had both prices and a Risk Gate approval. '
 $('solFinding').textContent=n(r.aligned)+' of '+n(r.reviews)+' Solana reviews met six public conditions. '+(r.aligned?gate+n(r.impact)+' hit the price impact limit, '+n(r.cost)+' failed the cost check and '+n(extra)+' had other issues.':'No review reached that stage.')
 const amount=n(r.same)+' of '+n(r.aligned)+' used the same initial amount as the wallet model. '
 const after=r.full?((r.same===r.full?'All '+n(r.full):n(r.full))+' used the entire 82¢ per trade before fees. A smaller order needs a fresh price.'):'Every real order needs a fresh price at the final size.'
 $('solAmount').textContent=r.aligned?amount+after:'The public study did not authorize a swap.'
 $('sizeLink').href=a.link
}
function catalog(){
 const index=$('library')
 const labels={all:'All reports',orders:'Buy checks',pools:'Routes & costs',rules:'Strategies',spot:'Market votes'}
 const controls=$('shelves')
 const pages=Array.from(index.querySelectorAll('.report'))
 const count=key=>pages.filter(el=>key==='all'||el.dataset.area===key).length
 for(const page of pages)page.prepend(node('span',labels[page.dataset.area],'kind'))
 function choose(active){
  for(const b of controls.children)b.setAttribute('aria-pressed',String(b.dataset.filter===active))
  for(const p of pages)p.hidden=active!=='all'&&p.dataset.area!==active
  $('shownCount').textContent='Showing '+count(active)+' of '+unit(pages.length,'report')
 }
 for(const [key,text]of Object.entries(labels)){
  if(!count(key))continue
  const b=node('button',text+' · '+count(key))
  b.type='button';b.dataset.filter=key
  b.setAttribute('aria-controls','library')
  b.addEventListener('click',()=>choose(key))
  controls.append(b)
 }
 choose('all')
}
overview()
catalog()
function cover(){
 const h=d.coverage
 const line=h.missing+' without a starting snapshot, '+h.empty+' with no selection and '+h.unpriced+' without a later price for any pick.'
 const full=h.missing+h.empty+h.unpriced+d.cash.starts===d.n
 if(!full||h.tags.length!==d.n)throw Error('unexpected start count')
 $('coverage').textContent=h.received+' of '+h.expected+' saved snapshots available. Across '+unit(d.n,'start')+' there were '+line+(h.partial?' Another '+unit(h.partial,'start')+' had only some later prices.':'')
 $('coverage').classList.toggle('partial',h.missing+h.unpriced+h.partial>0)
}
cover()
function sellIllustration(){
 const body=$('saleMath')
 function openCosts(){if(location.hash==='#saleMath'&&!body.hidden){body.open=true;body.scrollIntoView({block:'start'})}}
 addEventListener('hashchange',openCosts)
 if(!d.prices?.marks){body.hidden=true;return}
 const amount=id=>Number($(id).value)
 const money=(n,q=4)=>(n/1e9).toFixed(q)+'¢'
 const percent=x=>(x<0?'−':x>0?'+':'')+Math.abs(x).toFixed(2)+'%'
 const data=d.prices
 const exits=Object.keys(d.links).find(k=>k.endsWith('/Exits.html'))
 if(exits)$('mtReview').href=exits
 else $('mtReview').hidden=true
 function update(){
  const r=data.marks.find(r=>r.amount===amount('mtP')&&r.storage===amount('mtD')&&r.fee===amount('mtF')&&r.worse===amount('mtS'))
  if(!r)throw Error('unknown example')
  $('mtWallet').textContent='The purchase uses '+money(r.basis)+' including '+money(r.deposit)+' in deposits and '+money(r.tx)+' for the entry fee.'
  const problems=[]
  if(!r.gap)problems.push('the 95% resale check')
  if(!r.stop)problems.push('the opening stop check')
  $('mtReady').textContent=problems.length?'This example fails '+problems.join(' and ')+'. The targets below are hypothetical.':'This example clears two cost checks. A real trade still needs both prices, verified balances and every approval.'
  $('mtFull').textContent=percent(r.positive)
  $('mtFirst').textContent=percent(r.first)
  $('mtSecond').textContent=percent(r.second)
  $('mtTrigger').textContent='First price check at '+percent(r.markFirst)+' · Sell half'
  $('mtTrigger2').textContent='Next price check at '+percent(r.markSecond)+' · Sell half of what remains'
  $('mtCost').textContent='At an unchanged price, a full round trip would leave '+money(-r.change,3)+' less available. The first half-sale needs to return at least '+money(r.firstCash)+' after its own fee to reach the first target.'
  $('mtMove').textContent='The staged model checks the 15% stop against a displayed move of '+percent(r.markStop)+' or lower. The earlier 15-minute model checks resale proceeds. '+(r.minSafe>=0?'Even a flat price would trigger that earlier stop.':'A drop greater than about '+Math.abs(r.minSafe).toFixed(3)+'% would trigger that earlier stop.')
 }
 for(const k of ['mtP','mtD','mtF','mtS'])$(k).addEventListener('change',update)
 update()
 if(location.hash==='#saleMath')requestAnimationFrame(openCosts)
}
sellIllustration()

function compareHistory(){
 const root=$('historyLens'), study=d.allPassed
 if(!study?.events||!Object.keys(study.events).length){root.hidden=true;return}
 const selector=$('pastPair'),score=$('pastScore'),chart=$('pastBar'),box=$('pastValues')
 const options=Object.keys(study.events).sort()
 const label=s=>{const q=study.events[s][0].quote;return s.slice(0,-q.length)+' / '+q}
 for(const symbol of options)selector.add(new Option(label(symbol),symbol))
 selector.value=options.includes('TAOUSDT')?'TAOUSDT':options[0]
 score.value=study.events[selector.value].some(x=>x.yes===10)?'10':'0'
 const dollars=n=>n==null?'Unknown':'$'+n.toLocaleString('en-US',{maximumFractionDigits:8})
 const mean=(a,k)=>a.length?a.reduce((z,r)=>z+r[k],0)/a.length:null
 let cases=[],index=0
 function card(title,value,mood){
  const el=node('article','');el.append(node('span',title),node('b',value,mood||''));box.append(el)
 }
 function detail(title,value,foot,mood){
  const el=node('div','')
  el.append(node('small',title),node('b',value,mood||''),node('small',foot))
  $('pastTrace').append(el)
 }
 function chooseEvent(i,move=false){
  if(i<0||i>=cases.length)return
  index=i
  const r=cases[i]
  for(const [j,bar] of [...chart.children].entries())bar.setAttribute('aria-pressed',String(j===i))
  const active=chart.children[i]
  if(active)chart.scrollLeft=active.offsetLeft-(chart.clientWidth-active.offsetWidth)/2
  if(move)active.focus({preventScroll:true})
  $('pastTrace').replaceChildren()
  $('pastWhen').textContent=r.at+' · Israel time'
  $('pastWhy').textContent=label(selector.value)+' · '+r.yes+'/12 YES · '+(r.lead?'Category pick':'Passed, another coin led the category')+'. '+(r.minimum==null?'Minimum unknown.':dollars(r.minimum)+' exchange minimum'+(r.minimum>.82?' exceeds the 82¢ limit.':' fits 82¢. Other checks remain.'))
  $('pastIndex').textContent=(i+1)+' / '+cases.length
  $('pastBack').disabled=i<1
  $('pastForward').disabled=i+1>=cases.length
  const elapsed=r.seconds==null?'Price missing':Math.floor(r.seconds/60)+'m '+String(r.seconds%60).padStart(2,'0')+'s later'
  detail('Previous 24 hours',pct(r.previous),'At the vote',cls(r.previous))
  detail('Starting ask',dollars(r.ask),'Seller’s price')
  detail('Later bid',dollars(r.bid),elapsed)
  detail('After costs',pct(r.after),r.after==null?'No result':pct(r.spot)+' before cost',cls(r.after))
 }
 function draw(){
  const rows=study.events[selector.value]
  cases=rows.filter(r=>score.value==='0'||r.yes===Number(score.value))
  const pairs=cases.filter(x=>x.after!=null)
  const before=mean(pairs,'previous'),after=mean(pairs,'after')
  const over=cases.filter(r=>r.minimum>.82).length
  const unknown=cases.filter(r=>r.minimum==null).length
  root.querySelector('.lensReview').hidden=root.querySelector('.lensChart').hidden=!cases.length
  $('pastPeriod').textContent=study.observed+' of '+study.scheduled+' starting snapshots available. '+label(selector.value)+' passed '+cases.length+' times at this score. '+(pairs.length===cases.length?(pairs.length?'Every pass had a later price.':''):'Both averages use the same '+pairs.length+' examples. '+(cases.length-pairs.length)+' had no later price.')
  $('pastCheck').textContent=cases.length?over+' above the 82¢ limit · '+(unknown?unknown+' with an unknown minimum · ':'')+cases.filter(r=>r.lead).length+' category picks. Public votes cannot spend money.':'No saved pass at this score. Choose another score or pair.'
  box.replaceChildren()
  card('Previous 24h average',pct(before),cls(before))
  card('Later average after costs',pct(after),cls(after))
  card('Positive after costs',pairs.length?pairs.filter(r=>r.after>0).length+' / '+pairs.length:'—')
  const lim=Math.max(.0001,...pairs.map(x=>Math.abs(x.after)))
  chart.replaceChildren()
  for(const [j,r]of cases.entries()){
   const btn=node('button','')
   btn.type='button'
   btn.title=r.at+' · '+r.yes+'/12 · '+(r.after==null?'Missing':pct(r.after))
   btn.setAttribute('aria-label',btn.title)
   if(r.after==null||r.after===0)btn.append(node('em',r.after==null?'×':'○'))
   else{
    const line=node('i','',cls(r.after))
    line.style.height=Math.max(2,45*Math.abs(r.after)/lim)+'%'
    line.style[r.after>0?'bottom':'top']='50%'
    btn.append(line)
   }
   btn.addEventListener('click',()=>chooseEvent(j))
   btn.addEventListener('keydown',e=>{
    if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.preventDefault();chooseEvent(index+(e.key==='ArrowRight'?1:-1),true)}
   })
   chart.append(btn)
  }
  $('pastLegend').textContent=pairs.length?'Centre line at 0% · Scale ±'+fmt(lim,3)+'%':'No priced pairs'
  if(cases.length)chooseEvent(0)
 }
 function autoOpen(){
  if(location.hash==='#historyLens'){root.open=true;root.scrollIntoView({block:'start'});if(cases.length)chooseEvent(index)}
 }
 $('pastForward').addEventListener('click',()=>chooseEvent(index+1))
 $('pastBack').addEventListener('click',()=>chooseEvent(index-1))
 selector.addEventListener('change',draw)
 score.addEventListener('change',draw)
 root.addEventListener('toggle',()=>{if(root.open&&cases.length)chooseEvent(index)})
 window.addEventListener('hashchange',autoOpen)
 draw()
 if(location.hash==='#historyLens')requestAnimationFrame(autoOpen)
}
compareHistory()

function matchedStudy(){
 const area=$('jointStudy')
 if(!d.joined){area.hidden=true;return}
 const src=d.joined
 const dollars=x=>x===null?'—':(Number(x)>0?'+':'')+fmt(Number(x),2)+'¢'
 const percent=x=>x===null?'—':(Number(x)>0?'+':'')+fmt(Number(x),2)+'%'
 const card=(title,value,tone='')=>{
   const el=node('article','');el.append(node('span',title),node('b',value,tone));$('jointStats').append(el)
 }
 function draw(){
   const k=$('jointGroup').value,t=$('jointSubset').value,id=Number($('jointHold').value)+Number($('jointStress').value)
   const g=src.groups[k],j=g.groups[t],cost=j.cases[id],threshold=src.hurdles[k][t][id]
   const text=t==='complete'?'Both prices were available at '+j.eligible+' starts.':t==='all'?'This includes every eligible start.':'One or both prices were missing at '+j.eligible+' starts.'
   $('jointCounts').textContent=g.reviews+' reviews on '+g.mints+' tokens left '+g.groups.all.eligible+' spaced starts with enough follow-up time. '+text+' At '+j.known+' of '+j.eligible+', a later market price was recorded 15–20 minutes afterward.'
   $('jointStats').replaceChildren()
   card('Rose before costs',j.positive+' / '+j.known)
   card('Average price move',percent(j.pct.mean),cls(Number(j.pct.mean)))
   card('Median price move',percent(j.pct.median),cls(Number(j.pct.median)))
   const line=k==='aligned'&&t==='complete'?'Both rises had failed the 1% price-impact check. ':''
   $('jointTake').textContent=line+'A later market price tells us how the market moved. It cannot prove what an actual sale would have paid.'
   const series=[['All '+j.known+' prices',j.known,cost.cents.mean],['Without the best',j.known-1,cost.cents.omit1],['Without the best two',j.known-2,cost.cents.omit2]]
   const peak=Math.max(...series.map(q=>Math.abs(Number(q[2]))))
   const chart=$('jointScale');chart.replaceChildren()
   for(const [name,n,m]of series){
     const box=node('div','','cashCase'),base=node('div','','cashBase'),bar=node('span','',cls(Number(m)))
     const x=Number(m)
     bar.style.width=(peak?Math.abs(x)/peak*48:0)+'%'
     bar.style[x>0?'left':'right']='50%'
     base.append(bar);box.append(node('b',name),base,node('strong',dollars(m),cls(x)))
     chart.append(box)
   }
   $('jointCaution').textContent=cost.positive+' of '+j.known+' would leave more spendable cash in this illustration. '+(Number(cost.cents.mean)>0&&Number(cost.cents.omit1)<=0?'The average turns negative without the best move.':'Removing the largest gains shows how sensitive this result is to a few prices.')
   const limit=Number(threshold.high_pct),missing=$('jointMissing')
   const move=limit>=0?'rise by more than about '+fmt(limit,2)+'% on average':'average better than a '+fmt(-limit,2)+'% drop'
   missing.replaceChildren(node('b',j.unseen+' missing follow-up prices'),node('p','For the full set of '+j.eligible+' starts to finish above zero, the missing prices would have to '+move+'. That is a calculated threshold. We don’t know how those prices moved.'))
 }
 for(const k of ['jointGroup','jointSubset','jointHold','jointStress'])$(k).addEventListener('change',draw)
 draw()
 function open(){if(location.hash==='#jointStudy'){area.open=true;area.scrollIntoView({block:'start'})}}
 addEventListener('hashchange',open)
 if(location.hash==='#jointStudy')requestAnimationFrame(open)
}
matchedStudy()


