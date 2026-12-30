const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const path=require('node:path'),fs=require('node:fs')
const assert=require('node:assert/strict'),{fileURLToPath,pathToFileURL}=require('node:url')
const site=path.resolve('../../../outputs/Pip-Leap/Desk/Today.html'),mode=process.argv[2],shot=process.argv.includes('shots')
assert.ok(mode==='published'||/^n\d+-r\d+-r\d+-\d+$/.test(mode))
const dest=mode==='published'?site:path.resolve('desk/copies/'+mode+'.html')
const url=pathToFileURL(dest).href
async function test(b,w){
 const c=await b.newContext({viewport:{width:w,height:w<700?860:985},offline:true,locale:'en-US',serviceWorkers:'block'})
 const p=await c.newPage();const errors=[],requests=[]
 p.on('pageerror',e=>errors.push(e.message))
 p.on('console',e=>{if(e.type()==='error')errors.push(e.text().slice(0,120))})
 p.on('request',r=>requests.push(r.url()))
 p.setDefaultTimeout(8000)
 await p.goto(url,{waitUntil:'load'})
 await p.evaluate(()=>document.fonts.ready);assert.deepEqual(errors,[])
 const input=await p.evaluate(()=>JSON.parse(document.getElementById('payload').textContent))
 assert.equal(await p.locator('#teams button').count(),8)
 const checkBar=p.locator('#activation')
 if(await checkBar.count()===1&&await checkBar.getAttribute('data-archive',{timeout:2500})==='setup'){
  assert.equal(await checkBar.count(),1)
  const voters=Number(input.run.match(/(\d+) voters/)[1])
  assert.equal(await checkBar.locator('h2').textContent(),voters+' of 12 voters reported')
  assert.equal(await checkBar.locator('form,input,button,[role=progressbar],.actMeter').count(),0)
  assert.match(await checkBar.textContent(),/can’t show whether swaps are enabled/)
  const handles=await checkBar.locator('a').evaluateAll(a=>a.map(v=>v.getAttribute('href')))
  assert.deepEqual(handles,['Setup-20261227.html#activation','Setup-20261228.json','#riskGate'])
  assert.equal(await p.locator('#riskGate').count(),1)
  assert.deepEqual(await checkBar.evaluate(p=>[p,...p.querySelectorAll('*')].filter(i=>i.clientWidth&&i.scrollWidth>i.clientWidth+2).map(i=>i.className||i.tagName)),[])
  if(shot&&[1366,390].includes(w))await checkBar.screenshot({path:path.resolve('desk/setup-archive'+w+'.png')})
 }else if(input.watchOnly){
  assert.equal(await checkBar.count(),1)
  const voters=Number(input.run.match(/(\d+) voters/)[1])
  const steps=voters===12?4:3
  assert.equal(await checkBar.locator('[role=progressbar]').getAttribute('aria-valuenow'),String(steps))
  assert.equal(await checkBar.locator('.done').count(),steps)
  assert.equal(await checkBar.locator('li.pending').count(),5-steps)
  assert.equal(await checkBar.locator('.actMeter strong').textContent(),steps*20+'%')
  assert.ok((await checkBar.locator('.actRisk').textContent()).includes('both risk checks'))
  assert.equal(await checkBar.locator('button,form,input').count(),0)
  await checkBar.locator('summary').press('Enter')
  assert.ok(await checkBar.locator('ol').isVisible())
  assert.deepEqual(await checkBar.evaluate(p=>[p,...p.querySelectorAll('*:not(i)')].filter(i=>i.clientWidth&&i.scrollWidth>i.clientWidth+2).map(i=>i.className||i.tagName)),[])
  if(shot&&[1366,390].includes(w))await checkBar.screenshot({path:path.resolve('desk/activation'+w+'.png')})
  await checkBar.locator('summary').press('Enter')
 }else assert.equal(await checkBar.count(),0)
 const selector=p.locator('#sizes')
 await selector.locator('summary').click()
 const sz=await p.evaluate(()=>JSON.parse(document.getElementById('payload').textContent).sizes)
 assert.deepEqual(await p.evaluate(()=>{
  const ctx=document.createElement('canvas').getContext('2d'),clip=[]
  for(const s of document.querySelectorAll('#sizes select')){
   const cs=getComputedStyle(s);ctx.font=cs.fontWeight+' '+cs.fontSize+' '+cs.fontFamily
   const free=s.clientWidth-parseFloat(cs.paddingLeft)-parseFloat(cs.paddingRight)-24
   for(const opt of s.options)if(ctx.measureText(opt.text).width>free)clip.push([s.id,opt.value,free])
  }
  return clip
 }),[])
 for(let i=0;i<2;i++){
  await p.selectOption('#sizePair',String(i))
  for(let k=0;k<3;k++){
   await p.selectOption('#sizeCharge',String(k))
   const stats=sz.cards[i].costs[k]
   assert.deepEqual(await p.locator('#sizes .sizeStats b').allTextContents(),stats.positive.map(t=>t+' of 25 up'))
   assert.ok((await p.locator('#sizeCap').innerText()).includes(stats.cap[1].with_deposit+' fit at '+sz.cards[i].pair[1]+'¢'))
   assert.equal((await p.locator('#sizeDifference').innerText()).startsWith('One '),k===1)
   assert.deepEqual(await p.evaluate(()=>[...document.querySelectorAll('#sizes,.sizeSwitch,.sizeStats,.sizeStats>div,.sizeStats b,.sizeSwitch label,#sizeBody')].filter(x=>x.scrollWidth>x.clientWidth+2).map(x=>x.tagName)),[])
  }
 }
 await p.selectOption('#sizePair','1')
 await p.selectOption('#sizeCharge','0')
 await selector.locator('summary').click()
 const statusPanel=p.locator('#startup')
 await statusPanel.locator('summary').click()
 assert.deepEqual(await statusPanel.locator('.bootcards b').allTextContents(),['26','27','8'])
 assert.equal(await statusPanel.locator('.pilotLinks a').first().getAttribute('href'),'Price-checks.json')
 assert.ok((await statusPanel.innerText()).includes('61 reviews'))
 assert.deepEqual(await p.evaluate(()=>[...document.querySelectorAll('.bootcards,.bootcards>div,.bootcards span,.routeBreak summary,.routeBreak>div,.bootbar')].filter(x=>x.scrollWidth>x.clientWidth+2).map(x=>x.tagName)),[])
 await statusPanel.locator('summary').click()
 assert.equal(await p.locator('#coinSet .pilotLine').count(),9)
 await p.locator('#coinSet summary').click()
 for(const bp of ['20','0','50','20']){
   await p.selectOption('#pilotCost',bp)
   const m=await p.evaluate(()=>JSON.parse(document.getElementById('payload').textContent).holding)
   const c=m.cases[bp]
   assert.deepEqual(await p.locator('.timeWindow b').allTextContents(),[c.short.mean,c.day.mean].map(x=>(x>0?'+':'')+x.toFixed(3)+'%'))
   for(const [i,z]of m.choices.entries()){
     for(const name of ['short','day'])assert.ok(Math.abs((100-Number(bp)/100)*z[name]/z.ask-100-c[name].returns[i])<1e-10)
   }
   assert.deepEqual(await p.evaluate(()=>[...document.querySelectorAll('.pilotCompare,.timeWindow,.timeWindow article,.timeWindow b,.pilotLine,.pilotLine span,.updateReceipt')].filter(q=>q.clientWidth>0&&q.clientWidth+1<q.scrollWidth).map(x=>[innerWidth,x.className||x.tagName,x.textContent.slice(0,12),x.clientWidth,x.scrollWidth]).slice(0,5)),[])
 }
 await p.locator('#coinSet summary').click()
 await p.evaluate(()=>window.scrollTo(0,0))
 const reports=input.newReports
 assert.equal(reports.assessments,reports.rows.reduce((t,k)=>t+k.teams.length,0))
 assert.equal(await p.locator('#receiptChoice option').count(),reports.rows.length)
 assert.ok(reports.distinct<=reports.assessments&&reports.leads<=8)
 for(let idx=reports.rows.length-1;idx>=0;idx--){
  await p.locator('#receiptChoice').selectOption(String(idx))
  assert.equal(await p.locator('#replyNote').textContent(),reports.rows[idx].note)
  assert.ok((await p.locator('#replyChain').textContent()).includes('Director'))
 }
 assert.equal(input.work.pending+input.work.waiting+input.work.outside,119)
 assert.ok((await p.locator('#closed').textContent()).startsWith(input.teams.reduce((tot,t)=>tot+t.complete,0)+' reports'))
 assert.ok((await p.locator('#statusage').textContent()).includes('snapshot'))
 assert.ok(input.teams.every(t=>t.contributors<=t.members&&t.complete>=t.contributors&&t.complete<=2*t.contributors))
 assert.equal(input.teams.reduce((t,a)=>t+a.pending,0),input.work.pending)
 assert.equal(input.teams.reduce((t,a)=>t+a.waiting,0),input.work.waiting)
 assert.ok((await p.locator('#workline').textContent()).startsWith(input.work.pending+' task'))
 assert.ok((await p.locator('#workcheck').textContent()).includes(input.work.time))
 assert.equal(await p.locator('#strip i').count(),input.n)
 assert.equal(await p.locator('#positive').textContent(),input.cash.above+' / '+input.cash.paired)
 const fit=async()=>assert.deepEqual(await p.evaluate(()=>Array.from(document.querySelectorAll('html,body,.wrap,.kpis,.panel,.fleet,.teams button,.card,.report,td,.pager,button,.tablebox,.strip,.solBrief,#shelves,.quickTitle,.quickText,.replyPanel,.replyText,.replyText label')).filter(n=>n.clientWidth>0&&n.scrollWidth>n.clientWidth+2).map(n=>[n.tagName,n.className,n.clientWidth,n.scrollWidth])),[])
 await fit()
 if(input.checkpoints){
  const z=input.checkpoints
  assert.ok(z.index>=0&&z.index<=3&&z.blocks.length===z.index+1)
  const file=fileURLToPath(new URL(await p.locator('#checkpointZip').getAttribute('href'),pathToFileURL(site)))
  assert.ok(file.startsWith(path.dirname(site)+path.sep)&&fs.statSync(file).isFile())
  assert.equal(require('crypto').createHash('sha256').update(fs.readFileSync(file)).digest('hex'),z.fingerprint)
  assert.equal(await p.locator('#whenReview').inputValue(),String(z.index))
  const checks=await p.evaluate(()=>{
   const pick=document.querySelector('#whenReview')
   const set=idx=>{pick.value=String(idx);pick.dispatchEvent(new Event('change'))}
   const fit=()=>{
    for(const v of document.querySelectorAll('#review, .reviewNumbers, .reviewNumbers>div,.reviewHead,.rvData,#reviewPanel,#reviewSteps,.reviewAside,#recordedVotes,#reviewSize'))if(v.clientWidth&&v.scrollWidth>v.clientWidth+1)throw Error(v.className+' overflow')
   }
   let used=0
   for(const r of d.checkpoints.blocks){
    set(r.index)
    if(r.missing){if(!$('reviewPanel').hidden)throw Error('missing results');continue}
    if($('reviewPanel').hidden||$('votesPerRole').children.length!==12||$('reviewKpis').children.length!==4||$('allSteps').children.length!==12)throw Error('review content')
    const one=x=>x.toLocaleString('en-US')
    const steps=Array.from(document.querySelectorAll('#reviewSteps b'),el=>el.textContent)
    const expected=['start','holder','two_plus','verified','impact','cost','actual_macro'].map(k=>one(r.motor[k]))
    if(JSON.stringify(steps)!==JSON.stringify(expected))throw Error('incorrect stage')
    if($('reviewSize').children[2].querySelector('b').textContent!==one(r.principal[2]))throw Error('amount')
    $('recordedVotes').open=true;fit();$('recordedVotes').open=false;fit()
    const prev=r.motor.impact
    r.motor.impact=r.records+1;set(r.index)
    if(!$('reviewPanel').hidden||$('votesPerRole').childElementCount||$('roomFinding').textContent)throw Error('stale counts')
    r.motor.impact=prev;set(r.index)
    if($('reviewPanel').hidden)throw Error('recovery')
    used++
   }
   set(d.checkpoints.index)
   return used
  })
  assert.equal(checks,z.blocks.filter(a=>!a.missing).length)
  if(shot&&[1366,390].includes(w))await p.locator('#review').screenshot({path:path.resolve('desk/safety'+w+'.png')})
  await p.evaluate(()=>window.scrollTo({top:0,behavior:'instant'}))
 }
 if(shot&&[1366,390].includes(w)){
   await p.screenshot({path:path.resolve('desk/report'+w+'.png')})
   await p.locator('#signals').evaluate(x=>x.scrollIntoView())
   await p.screenshot({path:path.resolve('desk/detail'+w+'.png')})
 }
 const prices=await p.evaluate(()=>{
    const d=JSON.parse(document.getElementById('payload').textContent)
    const e=k=>document.getElementById(k)
    e('saleMath').open=true
    let examined=0
    const fmt=x=>(x<0?'−':x>0?'+':'')+Math.abs(x).toFixed(2)+'%'
    const require=(c,m)=>{if(!c)throw Error(m)}
    for(const row of d.prices.marks){
      for(const [k,id] of [['amount','mtP'],['storage','mtD'],['fee','mtF'],['worse','mtS']])e(id).value=String(row[k])
      e('mtS').dispatchEvent(new Event('change'))
      for(const [k,id] of [['first','mtFirst'],['second','mtSecond'],['positive','mtFull']])require(e(id).textContent===fmt(row[k]),'payoff')
      const status=e('mtReady').textContent
      require(!status.includes('95%')===row.gap&&!status.includes('opening stop')===row.stop,'entry')
      require(e('mtWallet').textContent.includes((row.basis/1e9).toFixed(4)+'¢'),'basis')
      require(e('mtCost').textContent.includes((-row.change/1e9).toFixed(3)+'¢'),'debit')
      require(!/NaN|undefined|Infinity/.test(e('mtResult').textContent),'number')
      for(const q of document.querySelectorAll('#saleMath,#saleMath label,#saleMath select,#saleMath p,.mtForm,.mtMeasures,.mtMeasures div,#mtResult b,#mtResult small')){
        require(!q.clientWidth||q.scrollWidth<=q.clientWidth+2,q.tagName+' '+q.id+' '+q.scrollWidth+' '+q.clientWidth)
      }
      examined++
    }
    for(const id of ['mtP','mtD','mtF','mtS']){
      const s=e(id);s.selectedIndex=Array.from(s.children).findIndex(opt=>opt.defaultSelected)
      if(s.selectedIndex===-1)s.selectedIndex=0
    }
    e('mtF').dispatchEvent(new Event('change'))
    require(e('mtFirst').textContent==='+41.34%'&&e('mtFull').textContent==='+17.49%','initial')
    return examined
 })
 assert.equal(prices,54)
 if(shot&&[1366,390].includes(w)){
    await p.locator('#saleMath').screenshot({path:path.resolve('desk/amount'+w+'.png')})
 }
 await p.locator('#saleMath').evaluate(x=>x.open=false)
 const checked=await p.evaluate(()=>{
  const d=JSON.parse(document.getElementById('payload').textContent)
  const el=id=>document.getElementById(id)
  const all=Array.from(el('library').children)
  if(!el('coverage').textContent.startsWith(d.coverage.received+' of '+d.coverage.expected)||
      d.coverage.missing+d.coverage.empty+d.coverage.unpriced+d.cash.starts!==d.n||
      document.querySelectorAll('#strip .missing').length!==d.coverage.missing+d.coverage.unpriced)throw Error('availability')
  const need=(ok,m)=>{if(!ok)throw Error(m)}
  need(el('deskSaved').textContent==='Saved '+d.published&&el('savedMode').textContent===(d.watchOnly?'Swaps off':'Unverified'),'status')
  need(el('summarySol').hidden===!d.amounts?.stats,'overview')
  if(d.amounts?.stats){
   const a=d.amounts,r=a.stats,blocks=d.readiness.blocks
   const n=x=>x.toLocaleString('en-US')
   for(const k of Object.keys(r))need(r[k]===a.rows.reduce((s,b)=>s+b[k],0),'totals')
   need(a.rows.every((v,i)=>v.aligned===blocks[i].route.yes&&v.impact===blocks[i].route.impact&&v.full<=v.same),'window')
   need(el('solFinding').textContent.startsWith(n(r.aligned)+' of '+n(r.reviews)),'finding')
   need(!r.aligned||el('solAmount').textContent.startsWith(n(r.same)+' of '+n(r.aligned)),'size')
   need(el('sizeLink').getAttribute('href')===a.link&&a.link in d.links,'size link')
   need(blocks.every(b=>b.window.includes(' – '))&&el('scopeSol').textContent.startsWith(blocks[0].window.split(' – ')[0]),'date')
  }
  const buttons=Array.from(el('shelves').children)
  need(all.length===Object.keys(d.links).length&&buttons.length>=3,'inventory')
  let visible=0
  for(const b of buttons){
    b.click()
    const tag=b.dataset.filter
    const group=all.filter(a=>!a.hidden)
    if(tag!=='all')visible+=group.length
    need(b.getAttribute('aria-pressed')==='true'&&buttons.filter(a=>a.getAttribute('aria-pressed')==='true').length===1,'pressed')
    for(const item of all){
      const show=tag==='all'||tag===item.dataset.area
      need((item.offsetWidth>0)===show&&show===!item.hidden,'filter')
      need(item.getAttribute('href') in d.links&&item.querySelector('.kind')?.innerText.length>0,'link')
    }
    need(el('shownCount').textContent.startsWith('Showing '+group.length+' of '+all.length),'count')
    need(document.documentElement.scrollWidth<=innerWidth+1,'width')
    need(!/undefined|NaN|Infinity/.test(document.body.innerText),'text')
  }
  buttons[0].click()
  need(visible===all.length,'category partition')
  return visible
 })
 assert.equal(checked,Object.keys(input.links).length)
 const pages=await p.evaluate(()=>{
   const d=JSON.parse(document.getElementById('payload').textContent)
   const get=id=>document.getElementById(id)
   let seen=0,all=0
   for(const x of get('teams').children){
      if(d.dispatches.length){
        x.click()
        if(get("dispatch").hidden)throw Error('briefing hidden')
        for(const [i,row]of d.dispatches.entries()){
           get("which").value=String(i)
           get("which").dispatchEvent(new Event("change"))
           const w=get('brief')
           if(row.reports[x.dataset.key].some(v=>!w.textContent.includes(v))||w.scrollWidth>w.clientWidth+1)throw Error('wrong briefing')
        }
      }
      x.click()
      if(!get('focus').textContent.includes(d.teams.find(t=>t.key===x.dataset.key).note))throw Error('wrong team')
   }
   for(const opt of get('pick').options){
     get('pick').value=opt.value;get('pick').dispatchEvent(new Event('change'))
     let rows=0
     do{
       rows+=get('coinRows').children.length
       if(get('next').disabled)break
       if(rows>d.rows.length)throw Error('pages')
       get('next').click()
     }while(true)
     if(!get('prev').disabled)get('prev').click()
     if(opt.value==='all')all=rows;else seen+=rows
   }
   return {seen,all}
 })
 assert.equal(pages.seen,input.rows.length);assert.equal(pages.all,input.rows.length)
 assert.equal(await p.locator('.checkpoint').count(),input.work.history.length)
 assert.equal(await p.locator('.census meter').count(),input.sessions.length)
 assert.equal(input.runCount,input.sessions[0].total)
 assert.equal(input.teams.reduce((s,t)=>s+t.outside,0),input.work.outside)
 assert.deepEqual(await p.locator('.census meter').evaluateAll(arr=>arr.map(m=>m.value)),input.sessions.map(s=>s.total))
 for(const t of input.teams)assert.equal(t.pending+t.waiting+t.outside,t.members)
 if(input.joined){
  await p.locator('#jointStudy summary').click()
  const stats=await p.evaluate(()=>{
    const e=id=>document.getElementById(id)
    const content=JSON.parse(e('payload').textContent).joined
    let count=0
    for(const k of ['aligned','comparison'])for(const t of ['complete','incomplete','all'])for(const hold of [0,2])for(const stress of [0,1]){
      for(const [id,val] of [['jointGroup',k],['jointSubset',t],['jointHold',hold],['jointStress',stress]])e(id).value=String(val)
      e('jointGroup').dispatchEvent(new Event('change'))
      const i=hold+stress,j=content.groups[k].groups[t],q=j.cases[i],v=content.hurdles[k][t][i]
      if(e('jointStats').querySelector('b').textContent!==j.positive+' / '+j.known)throw Error('followup count')
      if(!e('jointTake').textContent.includes('prove'))throw Error('mark warning missing')
      if(!e('jointMissing').textContent.includes(Math.abs(Number(v.high_pct)).toFixed(2)))throw Error('unknown prices')
      const read=[...e('jointScale').querySelectorAll('strong')]
      if(read.length!==3)throw Error('cost distribution')
      for(const [ix,test]of ['mean','omit1','omit2'].entries())if(Math.abs(parseFloat(read[ix].textContent)-Number(q.cents[test]))>.005001)throw Error('cash rounding')
      if(!e('jointCounts').textContent.includes(j.known+' of '+j.eligible))throw Error('denominator')
      for(const x of e('jointStudy').querySelectorAll('.lensbody,.lensMetrics article,.cashCase,.lensReview,.lensFilters,select,#jointMissing')){
        if(x.scrollWidth>x.clientWidth+1)throw Error('joint overflow '+x.className+' '+x.id)
      }
      ++count
    }
    for(const [id,v]of [['jointGroup','aligned'],['jointSubset','complete'],['jointHold','2'],['jointStress','0']])e(id).value=v
    e('jointStress').dispatchEvent(new Event('change'))
    return count
  })
  assert.equal(stats,24)
  await fit()
  if(shot&&[1366,390].includes(w))await p.locator('#jointStudy').screenshot({path:path.resolve('desk/match'+w+'.png')})
  await p.locator('#jointStudy summary').click()
 }
 if(input.allPassed){
  const h=input.allPassed
  assert.equal(Object.values(h.events).flat().filter(x=>x.lead).length,input.rows.length)
  assert.equal(Object.values(h.events).flat().filter(r=>r.lead&&r.after!==null).length,input.cash.paired)
  assert.equal(h.scheduled,input.n)
  await p.locator('#historyLens summary').click()
  await fit()
  if(shot&&[390,1366].includes(w))await p.locator('#historyLens').screenshot({path:path.resolve('desk/after'+w+'.png')})
  const result=await p.evaluate(()=>{
    const el=id=>document.getElementById(id),events=JSON.parse(el('payload').textContent).allPassed.events
    let groups=0,checked=0
    const fail=(ok,n)=>{if(!ok)throw Error('After chart '+n)}
    for(const [k,values] of Object.entries(events)){
      el('pastPair').value=k
      el('pastPair').dispatchEvent(new Event('change'))
      for(const s of ['0','10','11','12']){
        groups++
        el('pastScore').value=s
        el('pastScore').dispatchEvent(new Event('change'))
        const list=values.filter(x=>s==='0'||x.yes===Number(s)),priced=list.filter(x=>x.after!=null)
        const bars=[...el('pastBar').children]
        const review=el('historyLens').querySelector('.lensReview')
        fail(bars.length===list.length&&review.hidden===!list.length,'selection')
        fail(el('pastValues').lastChild.lastChild.textContent===(priced.length?priced.filter(x=>x.after>0).length+' / '+priced.length:'—'),'count')
        fail(el('pastPeriod').textContent.includes(list.length+' times at this score'),'period')
        for(const r of priced)fail(Math.abs(100*(.998*r.bid/r.ask-1)-r.after)<1e-8,'net')
        for(const i of new Set([list.length-1,Math.floor(list.length/2),0])){
          if(!bars[i])continue
          bars[i].click()
          checked++
          fail(bars.filter(n=>n.getAttribute('aria-pressed')==='true').length===1&&bars[i].getAttribute('aria-pressed')==='true','picked')
          fail(el('pastWhen').textContent.includes(list[i].at)&&el('pastWhy').textContent.includes(list[i].yes+'/12'),'time')
          fail(el('pastBack').disabled===(i===0)&&el('pastForward').disabled===(i===list.length-1),'controls')
        }
      }
    }
    el('pastPair').value='TAOUSDT'
    el('pastScore').value='10'
    el('pastScore').dispatchEvent(new Event('change'))
    if(el('pastBar').children.length>1){
     el('pastBar').children[0].dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight'}))
     fail(el('pastIndex').textContent.startsWith('2 / '),'key')
     el('pastBack').click()
     fail(el('pastIndex').textContent.startsWith('1 / '),'prev button')
     el('pastForward').click()
     fail(el('pastIndex').textContent.startsWith('2 / '),'next button')
    }
    for(const n of document.querySelectorAll('#historyLens,.lensbody,.lensLine,.lensFilters,.lensGrid div,.lensReview,.lensMetrics article,.lensChart')){
      fail(n.scrollWidth<=n.clientWidth+1,'clipping '+n.className)
    }
    return {groups,checked}
  })
  assert.equal(result.groups,Object.keys(h.events).length*4)
  assert.ok(result.checked>0)
  await p.locator('#historyLens summary').click()
 }
 const missingLatest=input.checkpoints?.blocks.at(-1)?.missing===true
 if(missingLatest){
   assert.ok(await p.locator('#reviewPanel').isHidden())
   await p.selectOption('#whenReview','0')
   assert.ok(await p.locator('#reviewPanel').isVisible())
 }
 for(const s of await p.locator('summary').all()){await s.click();await fit()}
 if(missingLatest){
   await p.selectOption('#whenReview',String(input.checkpoints.index))
   assert.ok(await p.locator('#reviewPanel').isHidden())
   assert.equal(await p.locator('#votesPerRole').locator(':scope > *').count(),0)
   await fit()
 }
 for(const id of ['riskGate','startup','sizes']){
    await p.locator('#'+id).evaluate(el=>el.open=false)
    const anchor=p.locator('#summarySol a[href="#'+id+'"]')
    await anchor.click()
    await p.waitForFunction(id=>document.getElementById(id).open&&location.hash==='#'+id,id)
    await p.locator('#'+id+' summary').click()
    await anchor.click()
    await p.waitForFunction(id=>document.getElementById(id).open&&location.hash==='#'+id,id)
    if(shot&&[1366,390].includes(w))await p.locator('#'+id).screenshot({path:path.resolve('desk/'+id+'-'+w+'.png')})
 }
 const refs=await p.locator('.reports a, #directory, #jointStudy a').evaluateAll(nodes=>nodes.map(n=>n.getAttribute('href')))
 assert.ok(refs.length>=6)
 for(const href of refs){
   const f=fileURLToPath(new URL(href,pathToFileURL(site)))
   assert.ok(f.startsWith(path.resolve('../../../outputs')+path.sep))
   assert.ok(fs.statSync(f).isFile())
 }
 assert.deepEqual(errors,[])
 assert.ok(requests.every(x=>x===url||x.startsWith('data:')))
 console.log(w,'OK',input.runCount,pages.seen,'rows',refs.length,'reports',requests.length,'requests')
 await c.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await test(b,w)}).catch(e=>{console.log(String(e.stack).slice(0,800));process.exitCode=1})
