'use strict'
const {checkValue,expected,scaled}=require('./metrics.cjs')
const sectors={XLB:'Materials',XLE:'Energy',XLF:'Financials',XLI:'Industrials',XLK:'Technology',
 XLP:'Consumer staples',XLU:'Utilities',XLV:'Health care',XLY:'Consumer discretionary'}
function supplement(){
 const value=k=>document.getElementById(k).innerText.trim()
 const tiles=[...document.querySelectorAll('#tiles .tile')].map(e=>({name:e.querySelector('span').innerText.trim(),move:e.querySelector('strong').innerText.trim()}))
 const metric=k=>document.getElementById(k).getBoundingClientRect().width/document.getElementById(k).parentElement.getBoundingClientRect().width
 const buttons=[...document.querySelectorAll('button')].filter(b=>b.getClientRects().length)
 const ranges=buttons.map(b=>b.getBoundingClientRect())
 const over=ranges.some((r,i)=>ranges.slice(i+1).some(t=>Math.min(t.right,r.right)-Math.max(t.left,r.left)>1&&Math.min(t.bottom,r.bottom)-Math.max(t.top,r.top)>1))
 const text=Object.fromEntries(['span','extra','cost','matched','reason','spy-period','sector-period',
   'source-label','outcome','horizon-label','list-count'].map(k=>[k,value(k)]))
 return {tiles,text,over,beat:metric('beat-meter'),positive:metric('up-meter')}
}
function verifySupplement(doc,more,d,g,c){
 const {tiles,text,over,beat,positive}=more,{scan,study}=doc
 const expectedStats=expected(scan,d,g)
 let count=0;const errors=[]
 const test=(ok,q)=>{count++;if(!ok)errors.push(q)}
 test(!over,'buttons overlap')
 test(tiles.length===9,'sector tile count')
 for(const [ticker,label] of Object.entries(sectors)) {
  const row=scan.instruments.find(r=>r.ticker===ticker),tile=tiles.find(t=>t.name===label)
  test(tile&&checkValue(tile.move,scaled(row['return_'+d+'_pct']),'pct',true),'sector tile '+ticker)
 }
 test(Math.abs(beat-expectedStats.beats/expectedStats.total)<.01,'SPY bar')
 test(Math.abs(positive-expectedStats.positive/expectedStats.total)<.01,'up bar')
 const label={cash:'Cash condition',matched:'Condition met',withheld:'Check incomplete'}
 test(text.matched===label[scan.market.status],'status')
 test(scan.market.reasons.every(reason=>text.reason.includes(reason))&&text.reason.includes('Daily observation only.'),'condition')
 test(text['spy-period'].includes(String(d))&&text['sector-period'].includes(String(d))&&text['horizon-label'].includes(String(d)),'period labels')
 test(text['source-label'].includes(scan.first_session)&&text['source-label'].includes(scan.as_of)&&text['source-label'].replaceAll(',','').includes(String(scan.session_count)),'source dates')
 test(text['list-count']===expectedStats.names.length+' of '+scan.instruments.length+' listings','filtered count')
 const duration=study.coverage.full_months,fees=study.costs[c],caseSet=study.summaries[c]
 const amount=x=>Number(x)%1?Number(x).toFixed(2):String(Number(x))
 test(text.cost.includes('$'+amount(fees.fixed_usd)+' and '+(Number(fees.rate_per_leg)*100).toFixed(2)+'%'),'charge description')
 test(text.span.includes(duration+' complete months')&&text.span.includes('partial final month')===Boolean(study.coverage.incomplete),'full period coverage')
 const item=caseSet.breadth,avg=scaled(item.all.monthly_average)
 test(text.extra.includes(item.all.losing_months+' losing months'),'losing months')
 const dollars=text.extra.match(/[+−-]?\$[\d,]+\.\d{2}/g)||[]
 let j=0
 if(item.first_year)test(checkValue(dollars[j++],item.first_year.net,'usd',true),'first year')
 if(item.following)test(checkValue(dollars[j++],item.following.monthly_average,'usd',true),'later')
 if(caseSet.omit_best)test(checkValue(dollars[j++],caseSet.omit_best.all.monthly_average,'usd',true),'without best')
 if(item.rolling_years)test(text.extra.includes(item.rolling_years_at_goal+' of '+item.rolling_years+' overlapping years'),'rolling windows')
 const deltas=text.outcome.match(/\$[\d,]+\.\d{2}/g)||[]
 const deltaTrend=avg-scaled(caseSet.trend.all.monthly_average)
 const deltaSPY=avg-scaled(caseSet.passive.all.monthly_average)
 const abs=n=>n<0n?-n:n
 test(checkValue(deltas[0],abs(deltaTrend),'usd')&&text.outcome.includes(deltaTrend<0n?'reduced':deltaTrend>0n?'raised':'changed'),'against trend')
 test(checkValue(deltas[1],abs(deltaSPY),'usd')&&text.outcome.includes(deltaSPY<0n?'less':deltaSPY>0n?'more':'difference'),'against SPY')
 return {count,errors}
}
module.exports={supplement,verifySupplement}
