// Reproduce the synthetic concurrent evidence study using exact integer times and quote units.
function require(x,m){if(!x)throw Error(m)}
const modes=['fixed','ignore_quantity','constant_mark','delay_evidence']
const range=n=>Array.from({length:n},(_,i)=>i)
const metrics=['ballot','current','matched','capped','through2']
function cost(cents){
 // All numerators are in hundred-thousandths of a quote micro.
 const P=723662*100000, fee=50000*cents, locked=1521825*cents
 const entry=P+fee+locked
 const both=P+2*fee
 const spendable=both+locked
 const listed=729791
 return {cents,entry:entry/100000,capped:entry<=820000*100000,
    reserved:spendable/100000,minimum_trading:Math.ceil(both/100000),
    positive_trading:Math.floor(both/100000)+1,minimum_spendable:Math.ceil(spendable/100000),
    positive_spendable:Math.floor(spendable/100000)+1,
    trading_net:range(3).map(i=>listed-1+i-both/100000)}
}
function status(j,t,mode){
 const lag=mode==='delay_evidence'?2:0
 const inside=(a,b)=>t>=a&&t<b
 const M1=!inside(17+j,20+j+lag)
 const M4=!inside(37,39+lag)
 const M8=inside(5+lag,50)
 const votes=[[4,18],[10,26],[22,42],[29,47]].filter(([a,b])=>inside(a+j+lag,b+j))
 const ballot=M1&&M4&&M8&&votes.length>=2
 const forward=inside(14+j+lag,34+j)?1000000:inside(34+j+lag,47+j)?999999:null
 const reverse=inside(24+j+lag,39+j)?1000000:null
 const current=ballot&&forward!==null&&reverse!==null
 const matched=current&&(forward===reverse||mode==='ignore_quantity')
 const high=mode!=='constant_mark'&&(inside(27,30)||inside(35,38))
 const capped=matched&&cost(high?6130:6129).capped
 return {ballot,current,matched,capped}
}
function collect(bits){
 const runs=[]
 let start=null
 for(let i=0;i<=bits.length;i++){
  if(bits[i]&&start===null)start=i
  if(!bits[i]&&start!==null){runs.push([start,i]);start=null}
 }
 const count=bits.filter(Boolean).length
 require(count===runs.reduce((x,[a,b])=>x+b-a,0),'run count')
 return {runs,count,at30:bits[30]}
}
function trace(j,mode){
 const b=range(60).map(t=>status(j,t,mode))
 b.forEach((r,t)=>{
  r.through2=t<=57&&r.capped&&b[t+1].capped&&b[t+2].capped
  for(let u=1;u<metrics.length;u++)require(!r[metrics[u]]||r[metrics[u-1]],'nesting')
  if(mode==='fixed'){
   const s=t-j
   const w=s>=24&&s<26||s>=29&&s<34
   const exact=w&&!(t>=37&&t<39)
   require(exact===r.matched,'intersection')
   require((exact&&(t<27||t>=30&&(t<35||t>=38)))===r.capped,'joint gate')
  }
 })
 return {j,...Object.fromEntries(metrics.map(key=>[key,collect(b.map(x=>x[key]))]))}
}
function report(mode){
 const traces=range(15).map(j=>trace(j,mode))
 const summary=Object.fromEntries(metrics.map(key=>[key,{
  seconds:traces.reduce((n,d)=>n+d[key].count,0),
  any:traces.filter(d=>d[key].count>0).length,
  at30:traces.filter(d=>d[key].at30).map(d=>d.j)
 }]))
 return {summary,traces}
}
function run(){
 require(cost(6129).capped&&!cost(6130).capped,'currency crossing')
 require(cost(6129).trading_net.join() === '-1,0,1','net')
 require(cost(6130).trading_net.join() === '-2,-1,0','net')
 const results=Object.fromEntries(modes.map(k=>[k,report(k)]))
 for(const j of range(15))for(let t=0;t<60;t++){
  const base=status(j,t,'fixed')
  for(const m of modes.slice(1)){
   const x=status(j,t,m)
   require(m==='delay_evidence'?!x.capped||base.capped:!base.capped||x.capped,'direction')
  }
 }
 return {note:'Synthetic fixtures only. No decisions or order eligibility. The through2 metric is retrospective.',costs:[cost(6129),cost(6130)],results}
}
console.log(JSON.stringify(run(),null,2))
