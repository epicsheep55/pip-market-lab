'use strict'
// No code shared with the page author. Read only dated aggregate reports.
const assert=require('node:assert/strict')
const INDEX='SPY QQQ IWM EFA EEM DIA VTI VOO'.split(' ')
const SHARES='NVDA GOOGL GOOG COST XOM KO WMT JNJ JPM AAPL TSLA META AMZN MSFT AVGO AMD'.split(' ')
const SECTOR='XLB XLE XLF XLI XLK XLP XLU XLV XLY'.split(' ')
const STRATEGIES=['breadth','trend','passive','cash']
const SCALED=10n**12n
const group=s=>INDEX.includes(s)?'index':SECTOR.includes(s)?'sector':SHARES.includes(s)?'company':'other'
function scaled(text) {
 const raw=String(text),m=raw.match(/^(-?)([0-9]+)(?:\.([0-9]{1,12}))?$/)
 assert(m,'Invalid reference decimal')
 return (m[1]?-1n:1n)*(BigInt(m[2])*SCALED+BigInt((m[3]||'').padEnd(12,'0')))
}
function rounded(n){
 if(typeof n!=='bigint')n=scaled(n)
 const cents=((n<0n?-n:n)+5000000000n)/10000000000n
 return Number(cents)*(n<0n?-1:1) || 0
}
function numeric(text,unit,signed=false) {
 const s=String(text).trim().replace(/\u2212/g,'-').replace(/[,\s]/g,'')
 const units={pct:/^([-+]?\d+\.\d{2})%$/,pp:/^([-+]?\d+\.\d{2})pp$/i,usd:/^([-+]?\d+\.\d{2})$/}
 if(unit==='usd'&&!/^([+-]?\$|\$[-+]?)/.test(s))return null
 const m=(unit==='usd'?s.replace('$',''):s).match(units[unit])
 if(!m)return null
 if(signed && Number(m[1])>0&&!m[1].startsWith('+'))return null
 return Number(m[1].replace('.','')) || 0
}
function fraction(t) {
 const m=t.replace(/\s+/g,'').match(/^(\d+)(?:\/|of)(\d+)$/)
 return m&&[Number(m[1]),Number(m[2])]
}
function validate(scan,study,risk) {
 assert(scan.kind==='scan'&&study.kind==='test','Wrong report type')
 assert.equal(scan.as_of,study.as_of)
 assert.equal(scan.as_of,risk.as_of)
 assert.equal(scan.source_sha256,study.source_sha256)
 assert.equal(scan.source_sha256,risk.source_sha256)
 assert.equal(scan.instruments.length,scan.coverage.symbol_count)
 const rows=new Map(scan.instruments.map(x=>[x.ticker,x]))
 assert(rows.has('SPY')&&rows.size===scan.instruments.length,'Reference and unique ticker key')
 const n=SECTOR.filter(s=>rows.get(s)?.above_sma_200).length
 assert.equal(n,scan.market.sectors_above_200)
 assert.equal(scan.market.sectors_evaluated,9)
 assert.equal(scan.market.status,n>=5&&rows.get('SPY').above_sma_200?'matched':'cash')
 for(const x of scan.instruments) {
   for(const d of [21,63,252])scaled(x['return_'+d+'_pct'])
   assert.equal(typeof x.above_sma_200,'boolean')
   assert(scaled(x.drawdown_252_pct)<=0n)
   const diff=scaled(x.return_63_pct)-scaled(rows.get('SPY').return_63_pct)-scaled(x.excess_63_pp)
   assert(diff>=-1n&&diff<=1n)
 }
 let checks=0
 for(const method of STRATEGIES)for(const k of ['low','standard','stress']){
   const a=study.summaries[k][method].all
   const months=study.months.filter(row=>row.strategy===method&&row.cost===k)
   assert(months.length>0&&a.months===months.length)
   assert.equal(a.months_at_goal,months.filter(q=>scaled(q.net)>=4000n*SCALED).length)
   assert.equal(a.sales,months.filter(q=>q.sold).length)
   assert.equal(scaled(a.ending_value),scaled(months.at(-1).value))
   const net=months.reduce((t,r)=>t+scaled(r.net),0n)
   let total=scaled(a.net)
   const n=BigInt(months.length)
   assert(total-net>=-n&&total-net<=n,'Cumulative gain must match monthly observations')
   const err=total-scaled(a.monthly_average)*n
   assert(err>=-n&&err<=n,'Average must match gain')
   assert(scaled(a.ending_value)-scaled(a.opening_value)===total)
   assert.equal(risk.paths.filter(row=>row.cost===k&&row.strategy===method).length,1)
   checks+=8
 }
 return checks
}
function extract(){
 const text=(css,el=document)=>el.querySelector(css)?.innerText.trim()||''
 const visible=css=>Array.from(document.querySelectorAll(css)).filter(e=>e.getClientRects().length&&getComputedStyle(e).visibility==='visible')
 return {
   asOf:document.querySelector('#as-of')?.getAttribute('datetime'),stamp:text('#as-of'),
   spy:text('#spy-return'),beats:text('#beats'),positive:text('#positive'),sectors:text('#sector-above'),matched:text('#matched'),
   dateInHeading:text('h1'),words:text('body'),
   current:['#horizons','#groups','#costs'].map(c=>visible(c+' button[aria-pressed="true"]').map(b=>b.dataset.days||b.dataset.group||b.dataset.cost)),
   tickers:visible('#instruments tr[data-ticker]').map(e=>({
     ticker:e.dataset.ticker,category:e.dataset.group,visible:e.innerText.includes(e.dataset.ticker),
     ret:text('.return',e),gap:text('.gap',e),trend:text('.trend',e),draw:text('.draw',e)
   })),
   cases:visible('#cases tr[data-strategy]').map(e=>({key:e.dataset.strategy,
      sales:text('.sales',e),avg:text('.avg',e),end:text('.end',e),target:text('.target',e),loss:text('.loss',e)
   }))
 }
}
function checkValue(got,expected,unit,signed=false) {
  return numeric(got,unit,signed)===rounded(expected)
}
function expected(scan,days,filter) {
 const x=scan.instruments
 const spy=x.find(r=>r.ticker==='SPY')
 const move=r=>scaled(r['return_'+days+'_pct'])
 const ranked=x.filter(r=>filter==='all'||group(r.ticker)===filter)
 ranked.sort((a,b)=>a.ticker===b.ticker?0:a.ticker==='SPY'?-1:b.ticker==='SPY'?1:
            move(a)===move(b)?(a.ticker<b.ticker?-1:1):move(a)>move(b)?-1:1)
 const rest=x.filter(r=>r.ticker!=='SPY')
 return {spy:move(spy),beats:rest.filter(r=>move(r)>move(spy)).length,positive:rest.filter(r=>move(r)>0n).length,
         total:rest.length,sectors:x.filter(r=>SECTOR.includes(r.ticker)&&r.above_sma_200).length,
         names:ranked.map(r=>r.ticker),ranked,move}
}
module.exports={extract,checkValue,expected,validate,numeric,rounded,scaled,fraction,group,STRATEGIES}
