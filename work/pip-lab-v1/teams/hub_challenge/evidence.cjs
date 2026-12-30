'use strict'
// External study records and independent definitions. Nothing from the page builder.
const {path,fs,assert,digest,truth}=require('../profit_review/browser.cjs')
const sources=path.resolve(__dirname,'Sources.json')
assert.equal(digest(sources),'1dd854e24959b4de9eb1c486779b20b9b16c37017a95767e032bafe0a383396e')
const pins=JSON.parse(fs.readFileSync(sources))
const input={}
for(const [name,pin] of Object.entries(pins)){
 const file=path.resolve(__dirname,'..',name)
 assert.equal(digest(file),pin,name)
 input[name]=fs.readFileSync(file,'utf8')
}
const read=n=>JSON.parse(input[n+'.json'])
function rows(name){
 const [h,...r]=input[name+'.csv'].trim().split(/\r?\n/).map(x=>x.split(','))
 return r.map(t=>{assert.equal(t.length,h.length);return Object.fromEntries(h.map((key,i)=>[key,t[i]]))})
}
const units=(x,n=0)=>Number(x).toLocaleString('en-US',{minimumFractionDigits:n,maximumFractionDigits:n})
const usd=(x,n=2)=>'$'+units(Math.abs(x),n)
const s=read('solana_catalog/independent/Verified'),r=read('solana_catalog/Observed')
const d=read('dex_compare/Observed'),d2=read('dex_compare/independent/Verified')
const h=read('parallel_pilot/Hub'),c=read('parallel_pilot/independent/Checked').historical
const stress=read('parallel_pilot/stress/Results'),pairs=stress.paired_ns
const mid=k=>pairs.map(x=>x[k]).sort((a,b)=>a-b)[3]/1e6
assert.equal(s.pages,2)
assert.equal(Date.parse(r.finish_utc)-Date.parse(r.start_utc),s.total_ms)
assert.equal(Date.parse(d.sent_utc)-Date.parse(r.finish_utc),d2.source_completion_to_request_ms)
assert.equal(s.summary_sha256,d2.source_sha256)
assert.equal(s.distinct_base_mints,r.missing_times)
assert.deepEqual([r.rows,r.eligible,r.unique_mints,d2.counts.exact,s.shortlisted,c.audited,c.missing_times,d.transaction_directions.m5.none,d.transaction_directions.m5.sell_only,d2.verified_market_times],[s.rows,s.pools,s.distinct_base_mints,20,20,20,20,19,1,0])
assert.deepEqual([h.historical.completed_sales,h.historical.realized_net_micro,h.historical.local.proofs,h.historical.local.requests,h.historical.orders],[0,null,0,c.requests_matched,0])
assert.equal(pairs.length,7)
assert.ok(stress.evidence.complete_decisions_identical && mid('serial')<mid('parallel'))
const inds=read('index_levels/Summary'),daily=rows('index_levels/Daily'),sector=read('stock_daily/primary/Scan')
assert.deepEqual([daily.length,new Set(daily.map(x=>x.date)).size,inds.indexes.length,daily.at(-1).date,sector.as_of,sector.market.sectors_evaluated,inds.missing],[2902,2902,4,'2026-07-17','2026-07-17',9,0])
const funnel=[s.rows,s.pools,s.distinct_base_mints,d2.counts.exact,c.requests_matched,c.comparisons]
const balances=['prior/10/lot','prior/40/lot','all/10/lot','all/40/lot'].map(k=>usd(truth.small[k].cash))
for(const spread of [10,40]){
 const before=truth.small['prior/'+spread+'/lot'],full=truth.small['all/'+spread+'/lot']
 assert.equal(Number(before.cash),Number(full.milestones['2026-12-01'].available_cash))
 assert.equal(Number(full.milestones['2026-12-01'].outstanding_debit),0)
}
const stocks=rows('company_universe/results/Months').filter(r=>r.cost==='standard'&&r.mode==='retain')
const portfolio=(month,key)=>Number(stocks.find(r=>r.month===month&&r.strategy===key).closing)
const edge=month=>portfolio(month,'wide')-portfolio(month,'eight')
const funds=input['il_funds/README.md']
const weights=funds.match(/NVIDIA was ([\d.]+)% and Alphabet's two classes were ([\d.]+)% and ([\d.]+)%/)
const inside=weights.slice(1).reduce((a,b)=>a+Number(b),0)
const savings=input['il_savings/README.md'].match(/₪83,641\.09/)[0]
const bond=y=>{
 const par=40000*3.50*(1-.0025)/(1+.001)
 const exit=par*(.04/(1+y)+1.04/(1+y)**2)
 const after=exit*.999+par*.04*.85-.15*Math.max(exit-par,0)
 return after*.9975/3.50-40000
}
const home=input['il_property/README.md']
const ltv=Number(home.match(/Qualifying single home \| (\d+)%/)[1])/100
const forex=Number(home.match(/₪([\d.]+) per dollar/)[1])
const cap=read('venture_portfolio/Summary')
const scenarios=rows('venture_portfolio/Scenarios').filter(r=>r.calendar==='all'&&r.case==='friction'&&r.mode==='reinvest'&&r.winners==='1'&&r.G==='100')
const sale=m=>scenarios.find(r=>Number(r.exit_month)===m)
assert.ok(+sale(84).vs_spy>0 && +sale(120).vs_spy<0 && +sale(84).failed===9 && +sale(84).receipt_months===1)
const guide=[
 ['128','eight-company',usd(Math.round(edge('2026-06')/100)*100,0),usd(Math.round(edge('2025-12')),0),'survivors'],
 [units(inside,2)+'%',units(20+.8*inside,1)+'%','NVIDIA','Alphabet','80%','10%','No required S&P 500'],
 ['one trading day','deposit','bill'],
 [savings,'2026','per person across providers','investment tracks'],
 ['4%',usd(bond(.04)),'6%','lost '+usd(bond(.06)),'tax assumptions'],
 ['₪1 million','₪'+units((1-ltv)*1e6),units(ltv*100)+'%','₪'+units(40000*forex)],
 ['market timestamp','price impact','after-cost proceeds'],
 [usd(cap.per_startup_budget*cap.startup_count,0),'ten startups','Nine failed','100×','year seven',usd(sale(84).received),'year ten']
]
assert.ok(input['il_liquidity/README.md'].includes('within one trading day'))
assert.ok(input['il_bonds/README.md'].includes(usd(bond(.04)))&&input['il_bonds/README.md'].includes(usd(bond(.06))))
const gap=Math.floor(d2.source_completion_to_request_ms/1000)
const scanTerms=['28 Dec 2026','two-page','Raydium API v3',units(s.total_ms/1e3,3)+' seconds','All '+r.missing_times,'DEX Screener',Math.floor(gap/60)+' minutes '+(gap%60)+' seconds','Nineteen','zero verified market times','zero exact-size prices','zero completed sales','profit is unknown','four indexes',units(daily.length)+' sessions','July 17, 2026','nine sectors',units(stress.evidence.counts.input)+' invented','seven pairs',units(mid('serial'),1)+' ms',units(mid('parallel'),1)+' ms',c.held_on_repeat+' unchanged','16 full months','November 2026','December 1–27','simulated balances']
const scanEvidence={millis:s.total_ms,gapMilliseconds:d2.source_completion_to_request_ms,funnel,realized:h.historical.realized_net_micro,medians:[mid('serial'),mid('parallel')],balances,allTerms:scanTerms.length}
const marketsEvidence={advantageUSD:['2025-12','2026-06'].map(m=>edge(m).toFixed(2)),fundExposurePercent:[units(inside,2),units(20+.8*inside,1)],bondUSD:[bond(.04).toFixed(2),bond(.06).toFixed(2)],propertyBeforeFeesILS:[(1-ltv)*1e6,Math.round(forex*40000)],receiptUSD:sale(84).received,exitVsSPYUSD:[84,120].map(m=>(+sale(m).vs_spy).toFixed(2)),terms:guide.flat().length}
const normalized=s=>s.toLowerCase().replace(/\s+/g,' ').trim()
function differences(got){
 const failures=[]
 const need=(condition,reason)=>{if(!condition)failures.push(reason)}
 const scan=normalized(got.scan)
 for(const term of scanTerms)need(scan.includes(normalized(term)),'scanner missing '+term)
 for(const [i,n] of funnel.entries()){
  need(got.funnel[i]===n,'funnel row '+(i+1))
  need(Math.abs(got.percent[i]-100*n/s.rows)<.0001,'funnel proportion '+(i+1))
 }
 for(const [i,b] of balances.entries())need(got.small[i]===b,'replay position '+(i+1)+' requires '+b+' vs '+(got.small[i]||'absent'))
 for(const [i,terms] of guide.entries())for(const x of terms)
  need(normalized(got.markets[i]).includes(normalized(x)),'market '+i+' missing '+x)
 return failures
}
async function evidence(page){
 const open=async (name)=>page.locator('#pages [href="#'+name+'"]').click()
 await open('scans')
 const got=await page.evaluate(()=>{
  const scan=document.getElementById('scans').innerText
  const columns=[...document.querySelectorAll('.funnel>div')]
  const last=document.querySelector('#scans article:last-of-type h3')?.closest('article')?.innerText||''
  return {scan,funnel:columns.map(q=>Number(q.querySelector('b').innerText.replaceAll(',',''))),
   percent:columns.map(q=>parseFloat(q.style.getPropertyValue('--w'))),
   small:Array.from(last.matchAll(/\$\d+\.\d\d/g),m=>m[0]),markets:[]}
 })
 await open('markets')
 const buttons=page.locator('[data-market]')
 assert.equal(await buttons.count(),8)
 for(let i=0;i<8;i++){
  const item=buttons.nth(i)
  await item.focus()
  await page.keyboard.press(i%2?'Enter':'Space')
  assert.equal(await item.getAttribute('aria-pressed'),'true')
  assert.equal(await page.locator('[data-market][aria-pressed=true]').count(),1)
  assert.equal(await item.locator('[lang=he][dir=rtl]').count(),1)
  const id=await item.getAttribute('aria-controls')
  assert.equal(await page.locator('.marketDetail:visible').count(),1)
  got.markets.push(await page.locator('#'+id).innerText())
 }
 const issues=differences(got),rejected=[]
 if(!issues.length){
  const mutations=[['crossed months',r=>r.small[1]=r.small[3]],['price treated as comparison',r=>r.funnel[5]=1],['fake profit',r=>r.scan=r.scan.replace(/profit is unknown/i,'profit is zero')],['unit error',r=>r.percent[4]=30],['bond gain repeated',r=>r.markets[4]=r.markets[4].replace(usd(bond(.06)),usd(bond(.04)))],['cash invented',r=>r.markets[7]=r.markets[7].replace(usd(sale(84).received),'$400,000.00')],['stale count',r=>r.scan=r.scan.replace('2,902','2,901')],['parallel speed claim',r=>r.scan=r.scan.replace('703.6','693.6')]]
  for(const [key,fn] of mutations){
   const changed=structuredClone(got);fn(changed)
   assert.ok(differences(changed).length,key);rejected.push(key)
  }
 }
 return {scanEvidence,marketsEvidence,observedReplay:got.small,issues,rejected}
}
module.exports={evidence,studies:read('chart_data/Panel').studies,pins}

