'use strict'
const {local,withBrowser,links,assert,measures,pageOf,view,fs,path}=require('../../explore/qa.cjs')
const {createHash}=require('node:crypto')
const [pin,state]=process.argv.slice(2)
const test=pageOf(__dirname,'Roadmap',pin,state==='installed')
const manifest=JSON.parse(fs.readFileSync(test.p,'utf8').split('const model=')[1].split(';\nconst get=')[0])
const widths=[1280,390,320,360,414,499,642,735,736,800,900,901,1075,1512]
const full=async p=>{
 const m=await measures(p)
 assert.deepEqual(m.issues,[])
 assert(m.hot.every(x=>x[2]>=35))
 assert(!/undefined|@@|NaN|Infinity/.test(await p.innerText('body')))
 await links(p,test)
}
withBrowser(async b=>{
 let passBars=0,fallChecks=0,depositChecks=0,voteChecks=0,followups=0,freshViews=0,additional=0,periods=0,joins=0,coverage=0,selections=0,checks=0,segments=0,charges=0
 for(const w of widths)await local(b,test,w,w>900?1024:890,async p=>{
  const nav=p.locator('nav button')
  assert.equal(await nav.count(),6)
  assert.equal(await p.locator('#pct').innerText(),(manifest.steps[0].gone*25)+'%')
  assert.equal(await p.locator('nav .mini').count(),5)
  assert.equal(await p.locator('#asof').textContent(),manifest.asof)
  assert.equal(await p.locator('#references a').count(),2)
  if(!state&&[1280,390,320].includes(w))await view(p,test,w)
  for(const [i,s]of manifest.steps.entries()){
    const button=nav.nth(i)
    if(i===1){await button.focus();await p.keyboard.press('Enter')}else await button.click()
    await full(p)
    assert.equal(await button.getAttribute('aria-current'),'step')
    assert.equal(await p.locator('#headline').innerText(),s.title)
    assert.equal(await p.locator('#jobs li').count(),s.todo.length)
    assert.equal(await p.locator('#jobs .done').count(),i===0?s.gone:0)
    assert.equal(await p.locator('#track').isVisible(),!!s.n)
    if(s.n)assert.equal(await p.locator('#bar').evaluate(el=>el.value),100*s.gone/s.n)
    assert.equal(await p.locator('#next').textContent(),s.next)
    assert.equal(await p.locator('#observed').textContent(),s.observation)
    assert.equal(await p.locator('#statusnote').isVisible(),true)
    if(s.n)assert.equal(await button.locator('.mini span').evaluate(el=>el.style.width),(100*s.gone/s.n)+'%')
    assert((await p.locator('#owner').textContent()).endsWith(s.who))
    assert.equal(await p.locator('#history').isVisible(),i===1||i===4)
    assert.equal(await p.locator('#showruns').isVisible(),i===0)
    if(i===1||i===4){
      const keyColors=await p.locator('#blocks .shade span').evaluateAll(es=>es.map(el=>getComputedStyle(el,'::before').backgroundColor))
      assert.equal(new Set(keyColors).size,3)
      assert.deepEqual(await p.locator('#blocklist li:first-child i').evaluateAll(es=>es.map(el=>getComputedStyle(el).backgroundColor)),keyColors)
    }
    if((i===1||i===4)&&[1280,390].includes(w)){
     for(const k of ['full','restart'])for(const [key,rule]of Object.entries(manifest.history)){
      const reference=rule[k]
      await p.locator('#rule').selectOption(key)
      await p.locator('#period').selectOption(k)
      const joined=manifest.cross[key][k]
      const z=['both','sale_only','month_only','neither'].map(b=>joined[b])
      assert.equal(z.reduce((s,x)=>s+x,0),reference.cases)
      assert.deepEqual(await p.locator('#keylist b').allTextContents(),z.map(String))
      assert.deepEqual(await p.locator('#pieces span').evaluateAll(els=>els.map(e=>[e.hidden,Number(e.style.flexGrow)])),z.map(n=>[n===0,n]))
      assert((await p.locator('#together').innerText()).includes(joined.both+' of '+joined.n+' cases'))
      assert((await p.locator('#rescued').innerText()).startsWith(joined.free+' of '+joined.n+' '))
      assert.equal(await p.locator('#changeLink').getAttribute('href'),manifest.links.audit)
      if(key==='0'&&k==='restart')assert((await p.locator('#verdict').innerText()).includes('Five of 40'))
      if(key==='41'&&k==='restart')assert((await p.locator('#verdict').innerText()).includes('$7.9964'))
      const periodsExpected=manifest.periods[key][k].bars
      assert.equal(await p.locator('#blocklist li').count(),periodsExpected.length)
      for(const [n,v] of periodsExpected.entries()){
        const row=p.locator('#blocklist li').nth(n)
        const vals=[v.gain,v.loss,v.total-v.gain-v.loss]
        assert.equal(await row.locator('.tally').innerText(),v.gain+' / '+v.total+' ahead')
        assert.deepEqual(await row.locator('i').evaluateAll(es=>es.map(el=>[el.hidden,Number(el.style.flexGrow)])),vals.map(n=>[n===0,n]))
        assert((await row.locator('.margins').innerText()).startsWith(v.loss+' behind · '+vals[2]+' flat'))
        periods++
      }
      if(key==='daily'&&k==='full')assert((await p.locator('#verdict').innerText()).includes('36 matched'))
      joins++
      for(const [id,n] of Object.entries(reference.counts)){
       const d=id==='control'&&reference.daily_cases?reference.daily_cases:reference.cases/(id==='extra'?2:1),pct=100*n/d
       const ln=p.locator('.criterion[data-id="'+id+'"]')
       assert.equal(await ln.locator('b').textContent(),n+' / '+d+' · '+Number(pct.toFixed(1))+'%')
       assert(Math.abs(await ln.locator('.rail span').evaluate(el=>parseFloat(el.style.width))-pct)<0.001)
       checks++
      }
      assert.equal(await p.locator('#method').getAttribute('href'),manifest.links['hist'+key])
      for(const [id,field]of [['ending','cash'],['absent','no_asset']])
       assert.equal(await p.locator('#'+id).textContent(),'$'+reference.ranges[field].join(' – $'))
      await full(p)
      if(!state&&key==='0'&&i===1&&k==='full')await p.locator('#history').screenshot({path:path.join(__dirname,'Trial-'+pin.slice(0,10)+'-'+w+'.png')})
      selections++
     }
    }
    assert.equal(await p.locator('#sample').isVisible(),i===0)
    assert.equal(await p.locator('#shortcuts').isVisible(),i===0)
    assert.equal(await p.locator('#latest').isVisible(),i===0)
    assert.equal(await p.locator('#recentRecall').isVisible(),i===0)
    if(i===0){
      await p.locator('#recentRecall summary').click()
      assert.deepEqual(await p.locator('#recentRecall .glance b').allTextContents(),['90','76','6','0'])
      assert.equal(await p.locator('#repeatProof').getAttribute('href'),manifest.links.revisit)
      await full(p)
      await p.locator('#recentRecall summary').click()
    }
    if(i===0){
     for(const s of ['all','exact50']){
      await p.locator('#segment').selectOption(s)
      const list=manifest.funnel[s]
      assert.equal(await p.locator('.stageHead').count(),list.length)
      for(let j=0;j<list.length;j++){
       const b=p.locator('#scan'+j),detail=p.locator('#note'+j)
       assert.equal(await b.locator('strong').textContent(),list[j]+' · '+Number((list[j]*100/list[0]).toFixed(1))+'%')
       await b.click()
       assert(await detail.isVisible())
       assert((await detail.innerText()).includes(manifest.funnel.checks[j].condition))
       assert((await detail.innerText()).includes(manifest.funnel.checks[j].next))
       if([320,390,1280].includes(w))await full(p)
       await b.click()
       assert(!(await detail.isVisible()))
       segments++
      }
      await full(p)
     }
     await p.locator('#segment').selectOption('all')
     await p.locator('#reasons summary').click()
     await full(p)
     await p.locator('#reasons summary').click()
     const lab=p.locator('#feeLab summary')
     await lab.focus();await p.keyboard.press('Enter')
     const checkPrice=async a=>{
      const fmt=t=>(t/1e4).toFixed(4)+'¢',n=475000+a*2
      assert.equal(await p.locator('#req95').textContent(),fmt(n))
      assert.equal(await p.locator('#even').textContent(),fmt(500000+2*a))
      assert.equal(await p.locator('#gap95').textContent(),fmt(Math.abs(482295-n)))
      assert.equal(await p.locator('#money').getAttribute('data-pass'),String(n<=482295))
      assert.equal(await p.locator('#feeText').textContent(),fmt(a))
      charges++
     }
     await checkPrice(30000)
     if(!state&&[390,1280].includes(w))await p.locator('#sample').screenshot({path:path.join(__dirname,'Funnel-'+pin.slice(0,10)+'-'+w+'.png')})
     for(const v of [0,3647,30000]){
      await p.locator('[data-fee="'+v+'"]').click()
      await checkPrice(v)
     }
     for(const v of [3646,3647,3648,3000,20000,29999,30000]){
      await p.locator('#allowance').fill(String(v));await checkPrice(v)
     }
     await full(p)
     await lab.click()
    }
    const info=p.locator('#example')
    assert.equal(await info.isVisible(),i===0||i===2)
    if(i===0||i===2){
     const summary=info.locator('summary')
     if(i===0){await summary.focus();await p.keyboard.press('Enter')}else await summary.click()
     assert(await info.evaluate(q=>q.open))
     await full(p)
     if(i===0&&[390,1280].includes(w)){
      for(const v of manifest.sizes){
       for(const [k,r]of [['capital','capital_cents'],['tier','tier_bps'],['bytes','size'],['bridge','bridge']])await p.locator('#'+k).selectOption(String(v[r]))
       for(const [k,m]of [['principal',v.principal],['need',v.recover]])assert.equal(await p.locator('#'+k).textContent(),(m/1000000).toFixed(6))
       assert.equal(await p.locator('#nominal').textContent(),v.plan_cents+'¢')
       assert.equal(await p.locator('#deposit').textContent(),'≈ '+(Number(v.deposit)*100).toFixed(2)+'¢')
       const why=await p.locator('#meaning').textContent()
       assert(v.possible?why.includes((v.required/1e6).toFixed(6)):why.includes('cannot qualify'))
      }
      if(!state)await info.screenshot({path:path.join(__dirname,'Case-'+pin.slice(0,10)+'-'+w+'.png')})
     }
     await summary.click()
     assert(!(await info.evaluate(q=>q.open)))
    }
    coverage++
  }
  await nav.first().click()
  assert.equal(await p.locator('#scanReview').getAttribute('href'),manifest.links.scanReview)
  assert.equal(await p.locator('#newchecks').isVisible(),true)
  await p.locator('#reviewCounts summary').click()
  for(const k of ['all','exact50']){
   await p.locator('#marketAmount').selectOption(k)
   const d=manifest.checksNow[k]
   for(const [field,id] of [['rows','reviewCount'],['preliminary','startingCount'],['approved','bothCount']])assert.equal(await p.locator('#'+id).innerText(),String(d[field]))
   assert((await p.locator('#scanLesson').innerText()).includes(d.quote+' of '+d.rows))
   assert.equal(await p.locator('#returnLesson').innerText(),manifest.comparisonNote)
   assert.equal(await p.locator('#whatBlocked').innerText(),manifest.scanFindings[k])
   assert.equal(await p.locator('#read').getAttribute('href'),manifest.links.latestReceipt)
   assert.equal(await p.locator('#latestReceipt').getAttribute('href'),manifest.links.latestReceipt)
   await full(p);freshViews++
   if(!state&&k==='exact50'&&[390,1280].includes(w))await p.locator('#reviewCounts').screenshot({path:path.join(__dirname,'Window-'+pin.slice(0,10)+'-'+w+'.png')})
  }
  await p.locator('#reviewCounts summary').click()
  await p.locator('#voteLesson summary').click()
  const ballots=await p.locator('#voteCase option').evaluateAll(xs=>xs.map(x=>x.value))
  assert.equal(new Set(ballots).size,7)
  for(const id of ballots){
   await p.locator('#voteCase').selectOption(id)
   const row=manifest.ballots.examples[id]
   assert.equal(await p.locator('#yesCount').innerText(),row.yes+'/12 YES')
   assert.equal(await p.locator('#ballotRows li').count(),12)
   assert.equal(await p.locator('#ballotRows .ok').count(),row.yes)
   assert.equal(await p.locator('#ballotRows .no').count(),row.no.length)
   assert.equal((await p.locator('#ballotRows small').allTextContents()).filter(t=>t!=='Optional').length,8)
   assert.equal((await p.locator('#ballotRows b').allTextContents()).filter(t=>t==='VETO').length,row.vetoes.length)
   assert.equal((await p.locator('#ballotResult').textContent())==='Vote passed',row.after_roster_gate)
   assert((await p.locator('#ballotWhy').textContent()).length>40)
   if(!state&&id==='ten_required_missing'&&[390,1280].includes(w))await p.locator('#voteLesson').screenshot({path:path.join(__dirname,'Votes-'+pin.slice(0,10)+'-'+w+'.png')})
   await full(p)
   voteChecks++
  }
  await p.locator('#voteLesson summary').click()
  await p.locator('#passCases summary').click()
  for(const win of ['restart','full']){
    await p.locator('#survivalWindow').selectOption(win)
    for(const h of ['24','48','72']){
      await p.locator('#usualHold').selectOption(h)
      const vs=manifest.tough[win][h]
      assert.deepEqual(await p.locator('#survivalBars meter').evaluateAll(ns=>ns.map(x=>x.value)),vs)
      assert.deepEqual(await p.locator('#survivalBars b').allTextContents(),vs.map(n=>n+'/2 · '+50*n+'%'))
      passBars+=vs.length
      if(!state&&h==='24'&&win==='restart'&&[390,1280].includes(w))await p.locator('#passCases').screenshot({path:path.join(__dirname,'Passes-'+pin.slice(0,10)+'-'+w+'.png')})
      await full(p)
    }
  }
  await p.locator('#passCases summary').click()
  await p.locator('#lockedExample summary').click()
  for(const bridge of ['none','present','new']){
   await p.locator('#practiceBridge').selectOption(bridge)
   for(const size of [165,170]){
    await p.locator('#practiceSize').selectOption(String(size))
    for(const back of [486374,516152]){
     await p.locator('#practiceBack').selectOption(String(back))
     const [v]=manifest.deposits.filter(t=>t.size===size&&t.bridge===bridge&&t.back===back)
     for(const [id,key]of [['rawDelta','immediate'],['freeDelta','released']]){
       const n=Number(v[key])
       assert.equal(await p.locator('#'+id).innerText(),(n<0?'−':'+')+(Math.abs(n)/10000).toFixed(2)+'¢')
     }
     assert.equal((await p.locator('#costResult').innerText()).startsWith('Blocked.'), !v.opening)
     assert((await p.locator('#unlockCost').innerText()).includes((v.recover_locked/1e6).toFixed(6)))
     if(!state&&bridge==='none'&&size===170&&back===516152&&[390,1280].includes(w))await p.locator('#lockedExample').screenshot({path:path.join(__dirname,'Deposits-'+pin.slice(0,10)+'-'+w+'.png')})
     if((size===170&&back===516152)||(size===165&&back===486374))await full(p)
     depositChecks++
    }
   }
  }
  await p.locator('#lockedExample summary').click()
  await p.locator('#cashWalk summary').click();await full(p);await p.locator('#cashWalk summary').click()
  const feeSummary=p.locator('#newchecks summary')
  await feeSummary.focus()
  await p.keyboard.press('Enter')
  assert.equal(await p.locator('#feeOption').inputValue(),'600')
  assert.equal(await p.locator('#laterRule').isVisible(),false)
  assert.equal(await p.locator('#reserveFees').isVisible(),true)
  assert.equal(await p.locator('#verifyDates').isVisible(),true)
  assert.equal(await p.locator('#failureTest').isVisible(),true)
  for(const period of ['restart','full']){
    await p.locator('#feeWindow').selectOption(period)
    for(const fee of ['0','200','600','30000']){
      await p.locator('#feeOption').selectOption(fee)
      const rows=manifest.reserved[period][fee]
      assert.deepEqual(await p.locator('#cashout output').allTextContents(),[rows.kucoin,rows.binance].map(r=>'$'+r.cash))
      assert.deepEqual(await p.locator('#cashout .exclusion b').allTextContents(),[rows.kucoin,rows.binance].flatMap(r=>['$'+r.no_best,'$'+r.no_asset]))
      assert.equal(await p.locator('#cashout .gain').count(),fee==='30000'?0:2)
      assert.equal((await p.locator('#proofText').innerText()).startsWith('Both lost'),fee==='30000')
      if(!state&&period==='restart'&&fee==='600'&&[390,1280].includes(w))await p.locator('#newchecks').screenshot({path:path.join(__dirname,'Budget-'+pin.slice(0,10)+'-'+w+'.png')})
      assert.equal(await p.locator('#paidAttempt').isVisible(),fee!=='30000')
      if(period==='restart'&&fee==='600')assert((await p.locator('#paidAttempt').innerText()).includes('wipe out either gain'))
      if(fee==='600'||fee==='30000')await full(p)
      additional++
    }
  }
  await p.locator('#feeRule').selectOption('peer')
  assert.equal(await p.locator('#feeOption').inputValue(),'0')
  assert.equal(await p.locator('#feeOption option:disabled').count(),2)
  assert((await p.locator('#resetNotice').innerText()).includes('Reset to None'))
  await p.locator('#feeRule').selectOption('weak')
  assert.equal(await p.locator('#feeOption').inputValue(),'0')
  assert.equal(await p.locator('#feeOption option:disabled').count(),0)
  assert((await p.locator('#resetNotice').innerText()).includes('Reset to None'))
  await p.locator('#feeRule').selectOption('peer')
  assert.equal(await p.locator('#laterRule').isVisible(),true)
  assert.equal(await p.locator('#failureTest').isVisible(),false)
  assert.equal(await p.locator('#paidAttempt').isVisible(),false)
  for(const period of ['restart','full']){
    await p.locator('#feeWindow').selectOption(period)
    for(const fee of ['0','200']){
      await p.locator('#feeOption').selectOption(fee)
      const vals=manifest.peer[period][fee]
      const dollars=n=>Number(n)<0?'−$'+n.slice(1):'$'+n
      assert.deepEqual(await p.locator('#cashout output').allTextContents(),[vals.kucoin,vals.binance].map(r=>dollars(r.cash)))
      assert.deepEqual(await p.locator('#cashout .exclusion b').allTextContents(),[vals.kucoin,vals.binance].flatMap(r=>[dollars(r.gross),dollars(r.cost)]))
      assert.equal(await p.locator('#cashout .loss').count(),2)
      if(!state&&period==='full'&&fee==='0'&&[390,1280].includes(w))await p.locator('#newchecks').screenshot({path:path.join(__dirname,'Peer-'+pin.slice(0,10)+'-'+w+'.png')})
      await full(p);additional++
    }
  }
  for(const [key,link] of [['guard','yesterdayLink'],['hold72','threeDaysLink'],['hold48','twoDaysLink']]){
   await p.locator('#feeRule').selectOption(key)
   assert.equal(await p.locator('#feeOption option:disabled').count(),2)
   assert.equal(await p.locator('#'+link).isVisible(),true)
   assert.equal(await p.locator('#'+link).getAttribute('href'),manifest.links[link])
   for(const win of ['full','restart']){
    await p.locator('#feeWindow').selectOption(win)
    for(const f of ['0','200']){
      await p.locator('#feeOption').selectOption(f)
      const rows=manifest.other[key][win][f],rs=[rows.kucoin,rows.binance]
      assert.deepEqual(await p.locator('#cashout output').allTextContents(),rs.map(r=>'$'+r.cash))
      assert.deepEqual(await p.locator('#cashout .exclusion b').allTextContents(),rs.flatMap(r=>['$'+r.no_best,'$'+r.no_asset]))
      assert.equal(await p.locator('#cashout .gain').count(),rs.filter(r=>Number(r.cash)>8).length)
      assert.equal(await p.locator('#paidAttempt').isVisible(),false)
      assert.equal(await p.locator('#reserveFees').isVisible(),false)
      assert.equal(await p.locator('#declineNote').isVisible(),key==='hold72')
      assert.equal(await p.locator('#drawdownLink').isVisible(),key==='hold72')
      const falls=await p.locator('#cashout .drop b').allTextContents()
      assert.deepEqual(falls,key==='hold72'?rs.flatMap(x=>[x.settled+'¢',x.marked+'¢']):[])
      if(key==='hold72'){
        const percents=await p.locator('#cashout .dropScale i').evaluateAll(vs=>vs.map(x=>parseFloat(x.style.width)))
        assert.equal(percents.length,4)
        assert(percents.every((v,i)=>Math.abs(v-parseFloat(falls[i]))<0.000001))
        fallChecks+=percents.length
      }
      if(!state&&key==='hold72'&&win==='restart'&&f==='0'&&[390,1280].includes(w))await p.locator('#newchecks').screenshot({path:path.join(__dirname,'Holds-'+pin.slice(0,10)+'-'+w+'.png')})
      await full(p)
      followups++
    }
   }
  }
  await p.locator('#feeRule').selectOption('weak')
  assert.equal(await p.locator('#feeOption option:disabled').count(),0)
  await feeSummary.click()
  const size=p.locator('#sizeTrail summary')
  await size.click();await full(p)
  assert.deepEqual(await p.locator('#sizeList b').allTextContents(),['75¢','82¢','75¢','82¢','75¢'])
  assert.equal(await p.locator('#sizeList .resumed').textContent(),'#1082¢')
  await size.click()
  await p.locator('#latest').click()
  assert.equal(await p.locator('#rule').inputValue(),'47')
  assert.equal(await p.locator('#period').inputValue(),'restart')
  assert((await p.locator('#verdict').innerText()).includes('XRP'))
  await full(p)
  if(!state&&[390,1280].includes(w))await p.locator('#history').screenshot({path:path.join(__dirname,'Rule-'+pin.slice(0,10)+'-'+w+'.png')})
  await nav.first().click()
  await p.locator('#showruns').click()
  assert.equal(await p.locator('#rule').inputValue(),'0')
  assert.equal(await p.locator('#period').inputValue(),'full')
  assert.equal(await p.evaluate(()=>document.activeElement.id),'rule')
  assert.equal(await p.locator('#history').isVisible(),true)
  await nav.last().click()
  for(let j=0;j<7;j++){await p.locator('#go').click();assert.equal(await p.locator('#headline').innerText(),manifest.steps[j%6].title)}
 })
 assert.equal(passBars,252)
 assert.equal(fallChecks,224)
 assert.equal(depositChecks,168);assert.equal(voteChecks,98);assert.equal(followups,168);assert.equal(freshViews,28)
 assert.equal(additional,168);assert.equal(segments,140);assert.equal(charges,154)
 assert.equal(joins,88);assert.equal(selections,88);assert.equal(checks,696);assert.equal(periods,220)
 const reader=createHash('sha256').update(fs.readFileSync(__filename)).digest('hex')
 const name=path.join(__dirname,'QA-'+pin.slice(0,12)+'-'+(state?'installed':'draft')+'.json')
 const rec=JSON.stringify({reader,pin,widths,coverage,selections,checks,segments,charges,joins,periods,additional,depositChecks,voteChecks,followups,freshViews,fallChecks,passBars},null,2)+'\n'
 if(!fs.existsSync(name))fs.writeFileSync(name,rec,{flag:'wx'})
 assert.equal(fs.readFileSync(name,'utf8'),rec)
 console.log('6 steps at 14 widths, links, keyboard, progress, next and return',coverage,pin)
}).catch(e=>{console.error(e);process.exitCode=1})
