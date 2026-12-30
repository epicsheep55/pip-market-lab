'use strict'
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const {sha,raw}=require('./contract.cjs')
const {validate}=require('./metrics.cjs')
const testid='cd8cc4688e041b5f20047414f5883b2877cf632794db33b9274f4ae664228e70'
const mock=JSON.parse(raw('mock/Results.json',testid))
assert.equal(mock.digest_type,'invented')
const docs=['Scan.json','Study.json','DailyRisk.json'].map(k=>JSON.parse(raw('mock/'+k,mock.digests[k])))
const valid=validate(...docs)
const caught=[]
assert.throws(()=>raw('mock/Results.json','0'.repeat(64)))
caught.push('wrong dossier pin')
assert.throws(()=>raw('mock/Scan.json',mock.digests['Study.json']))
caught.push('mismatched component pin')
for(const [id,action] of [
 ['duplicate ticker',([s])=>s.instruments[0].ticker=s.instruments[1].ticker],
 ['coverage',([s])=>s.coverage.symbol_count++],
 ['as-of',([,t])=>t.as_of='1900-01-01'],
 ['risk data drift',([,,r])=>r.source_sha256='B'],
 ['price series drift',([s])=>s.source_sha256='A'],
 ['SPY misidentified',([s])=>s.instruments.find(x=>x.ticker==='SPY').ticker='WRONG'],
 ['breadth threshold',([s])=>s.market.status='matched'],
 ['sector total',([s])=>s.market.sectors_above_200++],
 ['incorrect draw direction',([s])=>s.instruments[1].drawdown_252_pct='0.00000001'],
 ['peer gap',([s])=>s.instruments[1].excess_63_pp='72.123'],
 ['unpriced month',([,t])=>t.months.splice(0,1)],
 ['cash net',([,t])=>t.summaries.low.cash.all.net='0.01'],
 ['headline average',([,t])=>t.summaries.stress.passive.all.monthly_average='12345.00'],
 ['number of sales',([,t])=>t.summaries.standard.trend.all.sales++],
 ['end value',([,t])=>t.summaries.low.breadth.all.ending_value='40000.05'],
 ['months at goal',([,t])=>t.summaries.stress.cash.all.months_at_goal++],
 ['risk path duplicate',([,,r])=>r.paths.push(r.paths.find(q=>q.strategy==='breadth'))]
]){
 const group=structuredClone(docs)
 action(group)
 assert.throws(()=>validate(...group),id)
 caught.push(id)
}
const b=JSON.stringify({purpose:'Synthetic report changes only',inputs:mock.digests,mock:testid,source:sha(fs.readFileSync(__filename)),checker:sha(fs.readFileSync(path.join(__dirname,'metrics.cjs'))),accepted_checks:valid,mutations_rejected:caught},null,2)+'\n'
const dst=path.join(__dirname,'Mutations.json')
if(!fs.existsSync(dst))fs.writeFileSync(dst,b,{flag:'wx'})
assert.equal(fs.readFileSync(dst,'utf8'),b)
console.log('synthetic',valid,'checks with',caught.length,'rejections',sha(b))
