'use strict'
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict')
const {isDeepStrictEqual:same}=require('node:util')
const {checkValue,expected,validate,scaled,fraction,group,STRATEGIES}=require('./metrics.cjs')
const root=path.dirname(__dirname)
const sha=b=>crypto.createHash('sha256').update(b).digest('hex')
function raw(name,pin){
 const p=path.resolve(root,name)
 assert(p.startsWith(root+path.sep)&&fs.realpathSync.native(p).toLowerCase()===p.toLowerCase()&&fs.statSync(p).isFile(),'Use an approved local file')
 assert(/^[a-f0-9]{64}$/.test(pin),'Supply a full digest')
 const b=fs.readFileSync(p)
 assert.equal(sha(b),pin,'Digest did not match')
 return b
}
function load(mode,pin,receipt) {
 assert(['mock','preview','release'].includes(mode))
 assert.equal(mode==='mock',receipt==='cd8cc4688e041b5f20047414f5883b2877cf632794db33b9274f4ae664228e70')
 const project=mode==='mock'?'mock':'primary'
 const summary=JSON.parse(raw(project+'/Results.json',receipt))
 const [scan,study,risk]=['Scan.json','Study.json','DailyRisk.json'].map(k=>JSON.parse(raw(project+'/'+k,summary.digests[k])))
 const counts=validate(scan,study,risk)
 const name=mode==='release'?'Market.html':'Preview-'+pin.slice(0,12)+'.html'
 const code=raw(name,pin).toString('utf8').replace(/\r\n?/g,'\n')
 assert(!code.includes('@@'),'Unresolved template')
 const scripts=[...code.matchAll(/<script(?:\s[^>]+)?>(.*?)<\/script>/gis)]
 assert.equal(scripts.length,1)
 const script=scripts[0][1]
 const shab64=crypto.createHash('sha256').update(script).digest('base64')
 assert(code.includes("'sha256-"+shab64+"'"),'Page script must be hash-constrained')
 assert(code.includes("default-src 'none'")&&code.includes("connect-src 'none'")&&code.includes("base-uri 'none'")&&code.includes("form-action 'none'"),'Page must deny network access and forms')
 assert(!/\b(?:XMLHttpRequest|WebSocket|EventSource|localStorage|sessionStorage|indexedDB|sendBeacon|fetch|openDatabase|eval)\b/.test(script),'Unhandled browser functionality')
 const data=JSON.parse(script.match(/^const evidence=(\{.*\});$/m)?.[1]||'null')
 assert(data&&data.example===(mode==='mock'))
 assert.deepEqual(Object.keys(data).sort(),'assess cases date example market months pending range securities sessions start'.split(' ').sort(),'Unexpected data fields')
 assert.equal(data.date,scan.as_of)
 assert.equal(data.start,scan.first_session)
 assert.equal(data.sessions,scan.session_count)
 assert.equal(data.months,study.coverage.full_months)
 assert.equal(data.assess,study.assessment.simulation_check)
 assert.equal(data.pending,Boolean(study.coverage.incomplete))
 assert.deepEqual(data.market,scan.market)
 assert.deepEqual(data.range,[study.decisions[0].period,study.decisions.at(-1).period])
 assert.deepEqual(data.securities.map(x=>x.symbol).sort(),scan.instruments.map(x=>x.ticker).sort())
 for(const row of scan.instruments){
  const exp=data.securities.find(r=>r.symbol===row.ticker)
  assert.deepEqual(Object.keys(exp).sort(),['above','draw','mom','name','symbol','tag'],'No raw-price slots')
  assert.equal(exp.above,row.above_sma_200)
  assert.equal(exp.tag,group(row.ticker),'Ticker category '+row.ticker)
  assert.deepEqual(exp.mom,[21,63,252].map(n=>row['return_'+n+'_pct']))
  assert.equal(exp.draw,row.drawdown_252_pct)
  assert(!code.includes('"close":')&&!code.includes('"sma_200":'),'Price keys')
  for(const number of [row.close,row.sma_200]){
    assert(typeof number==='string'&&number.length>=14)
    assert(!code.includes('"'+number+'"'),'Raw decimal in payload')
  }
 }
 for(const k of ['low','standard','stress'])for(const [method,a] of Object.entries(study.summaries[k])){
  const y=a.all
  const d=risk.paths.find(x=>x.cost===k&&x.strategy===method)
  assert.deepEqual(data.cases[k][method],{
   end:y.ending_value,avg:y.monthly_average,target:y.months_at_goal,sales:y.sales,loss:d.with_entry.max_pct,
   bad:y.losing_months,year:a.first_year?.net??null,next:a.following?.monthly_average??null,
   years:a.rolling_years,hits:a.rolling_years_at_goal})
 }
 return {root,name,file:path.join(root,name),digests:summary.digests,pin,receipt,scan,study,risk,counts,mode}
}
function compare(doc,state,horizon,filter,cost){
 const {scan,study,risk,mode}=doc
 const exp=expected(scan,horizon,filter)
 const issue=[]
 let count=0
 const test=(ok,msg)=>{count++;if(!ok)issue.push(msg)}
 test(state.asOf===scan.as_of,'as-of attribute')
 const label=new Date(scan.as_of+'T12:00:00Z').toLocaleString('en-GB',{day:'numeric',month:'long',year:'numeric',timeZone:'UTC'})
 test(state.stamp===label,'full date')
 test((mode==='mock'?/Illustration only[\s·]+Invented prices/i:/Historical close[\s·]+US market/i).test(state.words),'scope label')
 test(!/\b(?:NaN|undefined|Infinity|%null|false USD|Live trading enabled)\b/.test(state.words),'invalid text')
 test(same(state.current,[[String(horizon)],[filter],[cost]]),'selected controls')
 test(checkValue(state.spy,exp.spy,'pct',true),'SPY movement')
 test(same(fraction(state.beats),[exp.beats,exp.total]),'ahead of SPY')
 test(same(fraction(state.positive),[exp.positive,exp.total]),'positive peers')
 test(same(fraction(state.sectors),[exp.sectors,9]),'sector count')
 test(!!state.matched,'market result')
 test(same(state.tickers.map(t=>t.ticker),exp.names),'ticker order')
 for(const row of state.tickers){
  const src=exp.ranked.find(q=>q.ticker===row.ticker)
  if(!src){test(false,'unknown ticker');continue}
  const k=row.ticker
  test(row.visible&&row.category===group(k),'category '+k)
  test(checkValue(row.ret,exp.move(src),'pct',true),'return '+k)
  test(checkValue(row.gap,exp.move(src)-exp.spy,'pp',true),'gap '+k)
  test(checkValue(row.draw,scaled(src.drawdown_252_pct),'pct'),'drawdown '+k)
  test((src.above_sma_200?/\babove\b/i:/\b(?:below|under|at)\b/i).test(row.trend),'trend '+k)
 }
 test(same(state.cases.map(x=>x.key).sort(),[...STRATEGIES].sort()),'economic rows')
 for(const row of state.cases) {
   const key=row.key,a=study.summaries[cost][key]?.all
   if(!a){test(false,'unrecognized case');continue}
   const worst=risk.paths.find(x=>x.cost===cost&&x.strategy===key).with_entry.max_pct
   test(row.sales.replace(/,/g,'')===String(a.sales),'sales '+key)
   test(checkValue(row.avg,a.monthly_average,'usd',true),'average '+key)
   test(checkValue(row.end,a.ending_value,'usd'),'ending '+key)
   test(row.target===String(a.months_at_goal)||same(fraction(row.target),[a.months_at_goal,a.months]),'hit months '+key)
   test(checkValue(row.loss,-scaled(worst),'pct'),'daily loss '+key)
 }
 return {checks:count,errors:issue}
}
module.exports={load,compare,sha,raw}
