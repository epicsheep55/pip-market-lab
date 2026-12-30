'use strict'
// PIP-294. Reconstruct the display data from the independent PIP-287 receipts only.
const {assert,path,fs,digest,pageOf,local,withBrowser,links,measures}=require('../../explore/qa.cjs')
const {keyboard}=require('../profit_review/browser.cjs')
const crypto=require('node:crypto')
const source=path.resolve(__dirname,'../company_only/independent')
function verified(file,expected){
  const p=path.join(source,file)
  assert.equal(digest(p),expected,file)
  return fs.readFileSync(p,'utf8')
}
const [pin]=process.argv.slice(2)
const preview=pageOf(path.resolve(__dirname,'../../companies'),'Companies',pin)
const html=fs.readFileSync(preview.p,'utf8')
const scripts=[...html.matchAll(/<script>([\s\S]*?)<\/script>/g)]
assert.equal(scripts.length,1)
assert(html.includes("'sha256-"+crypto.createHash('sha256').update(scripts[0][1].replaceAll('\r\n','\n')).digest('base64')+"'"))
const actual=JSON.parse(scripts[0][1].match(/const dataset=(.*);\r?\n/)[1])
const archive=JSON.parse(verified('Rebuilt.json','c784d113071e03b55bd43a6be0210c76cf3f931196e962146a8c445adcf84072'))
const second=JSON.parse(verified('Challenge.json','097c60248dd1702588559e9a17f302b665e58406e18bab4cc80d943f36b31d29'))
const inputs={}
function read(name){
  const hash=archive.sha256[name]||second.files[name]
  const raw=verified(name+'.csv',hash)
  assert(!raw.includes('"'))
  const [header,...lines]=raw.trimEnd().split(/\r?\n/),keys=header.split(',')
  assert.equal(lines.length,archive.rows[name]||second.rows[name])
  inputs[name]={rows:lines.length,sha256:hash}
  return lines.map(line=>{
    const values=line.split(',')
    assert.equal(values.length,keys.length)
    return Object.fromEntries(keys.map((k,i)=>[k,values[i]]))
  })
}
const A=read('Accounts'),M=read('Months'),S=read('Signals'),C=read('Challenge'),H=read('AllHoldings'),P=read('Pilot')
const dates=Array.from({length:126},(_,i)=>new Date(Date.UTC(2016,i,1)).toISOString().slice(0,7))
const firstClose={2016:archive.full_start}
for(const h of H)if(h.strategy==='drift'&&h.cost==='standard'&&h.exited.slice(5,7)==='01')firstClose[h.exited.slice(0,4)]=h.exited
assert.equal(Object.keys(firstClose).length,11)
const picks={}
for(const s of S){
  assert(s.signal<firstClose[s.year])
  picks[s.year+'|'+s.group]=[s.top.split('+'),+s.eligible,firstClose[s.year]]
}
const index=r=>r.strategy+'|'+r.cost
const c=x=>Math.round(Number(x)*100)||0
const detail=r=>[c(r.cash),c(r.fees),+r.loss_months,+r.goal_months,Math.round(+r.drawdown*10000),+r.closures,r.worst_month,c(r.worst)]
const grid={},counts={}
const keys=new Set(A.map(index))
assert.equal(keys.size,22)
assert.deepEqual(new Set(P.map(index)),keys)
assert(P.every(r=>+r.cash===8&&+r.fees===0&&+r.buys===0&&+r.sales===0&&+r.closures===0))
const roundBound={net:0,fees:0,firstEnd:0}
const maxDiff=(k,x,y)=>{const d=Math.abs(+x-y);assert(d<0.00001);roundBound[k]=Math.max(roundBound[k],d)}
for(const key of keys){
  const a=A.filter(r=>index(r)===key)
  const m=M.filter(r=>index(r)===key).sort((x,y)=>x.month.localeCompare(y.month))
  assert.deepEqual(m.map(r=>r.month),dates)
  const f=a.find(x=>+x.months===126)
  assert.equal(a.length,230)
  for(const r of a){
    const i=dates.indexOf(r.start)
    assert(i>=0&&dates[i+Number(r.months)-1]===r.end)
    maxDiff('net',r.net,+r.cash-40000)
    if(i===0)maxDiff('firstEnd',r.cash,+m[+r.months-1].closing)
  }
  maxDiff('fees',f.fees,m.reduce((s,x)=>s+Number(x.fees),0))
  assert.equal(+f.loss_months,m.filter(x=>+x.net<0).length)
  assert.equal(+f.goal_months,m.filter(x=>+x.net>=4000).length)
  assert.equal(+f.closures,H.filter(r=>index(r)===key).length)
  assert.equal(+f.closures,m.reduce((s,x)=>s+Number(x.closures),0))
  for(const [i,r]of m.entries()){
    maxDiff('net',r.net,+r.closing-(i?+m[i-1].closing:40000))
    assert(+r.daily_min<=+r.closing+1e-6&&+r.daily_max>=+r.closing-1e-6)
  }
  const trend=m.map(r=>['closing','net','fees','daily_min','daily_max'].map(k=>c(r[k])))
  const full=[...detail(f),f.peak,f.trough,...(pin==='cf12f13005eaf2e45d67311ae92692f301f40011b81c024688068d5089f149a5'?[Math.round(+f.max_weight*100),f.largest]:[Math.round(+f.max_weight*10000),f.largest,f.largest_day])]
  const annual=a.filter(x=>[60,66,6].includes(+x.months)).sort((l,r)=>l.start.localeCompare(r.start)).map(r=>[dates.indexOf(r.start),+r.months,...detail(r)])
  assert.deepEqual(annual.map(r=>r.slice(0,2)),[[0,60],[60,66],[120,6]])
  const g=grid[key]={full,trend,annual}
  counts[key]={}
  for(const n of [12,16]){
    const target=40000+4000*n
    const trials=a.filter(x=>+x.months===n).sort((l,r)=>l.start.localeCompare(r.start))
    assert.deepEqual(trials.map(r=>r.start),dates.slice(0,127-n))
    g['a'+n]=trials.map((r,i)=>[i,...detail(r),Number(+r.cash>=target)])
    const s=trials.map(r=>c(r.cash)).sort((x,y)=>x-y)
    counts[key][n]={starts:trials.length,belowCapital:trials.filter(x=>+x.cash<40000).length,
      hits:trials.filter(x=>+x.cash>=target).map(x=>x.start),low:s[0],median:s[(s.length-1)/2],high:s.at(-1)}
  }
  for(const field of Object.keys(g)){
    const u=actual.grid[key][field],v=g[field]
    assert.equal(u.length,v.length)
    for(let i=0;i<v.length;i++)assert.deepEqual(u[i],v[i],[key,field,i,JSON.stringify(u[i]),JSON.stringify(v[i])].join(' '))
  }
}
const focus=C.filter(r=>r.strategy==='drift'&&r.cost==='standard'&&r.start==='2025-03'&&+r.months===16)
assert.equal(focus.length,10)
assert.equal(focus.filter(x=>+x.cash<104000).length,6)
assert(focus.every(x=>c(x.baseline)===grid['drift|standard'].a16.at(-1)[1]))
const effects=focus.sort((a,b)=>+a.cash-b.cash).map(r=>[r.removed.replace(':',' '),c(r.cash)])
const expected={dates,picks,effects,grid}
assert.deepEqual(actual,expected)
assert.deepEqual(counts['drift|standard'][16].hits,['2025-03'])
assert.deepEqual(counts['drift|standard'][12].hits,[])
console.log('Matched PIP-287 data',Object.keys(inputs),counts['drift|standard'],roundBound)
const rounding={oneDecimalCounterfactual:{},twoDecimalErrors:0}
for(const [topic,list,col] of [['concentration',A.filter(r=>+r.months===126),'max_weight'],['fullRisk',A.filter(r=>+r.months===126),'drawdown'],['freshRisk',A.filter(r=>[12,16].includes(+r.months)),'drawdown']]){
  const examples=[]
  for(const row of list){
    const raw=+row[col]*100,shown=(Math.round(raw*100)/100).toFixed(1)
    if(shown!==raw.toFixed(1))examples.push([index(row),row.start,row.months,raw,shown])
    if((Math.round(raw*100)/100).toFixed(2)!==raw.toFixed(2))rounding.twoDecimalErrors++
  }
  rounding.oneDecimalCounterfactual[topic]={count:examples.length,samples:examples.slice(0,3)}
  console.log(topic,examples.length,examples.slice(0,3))
}
assert.equal(rounding.twoDecimalErrors,0)
const result={pin,inputs,roundBound,counts,effects,rounding}
module.exports={assert,path,fs,digest,local,withBrowser,links,measures,keyboard,expected,preview,result}
