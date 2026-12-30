// Deterministic 52-start challenge. Inputs are wholly synthetic.
function verifyFullSchedule() {
 const GROUPS='majors networks scaling defi ai infrastructure gaming payments memes'.split(' ')
 const range=n=>Array.from({length:n},(_,i)=>i)
 const sum=values=>values.reduce((x,y)=>x+y,0)
 const mean=values=>values.length?sum(values)/values.length:null
 const check=(v,s)=>{if(!v)throw Error(s)}
 const records={}
 for(let i=7;i<=60;i++){
   if([16,33,34,55].includes(i)){records[i]=null;continue}
   records[i]=range(9).map(j=>{
     if([12,29,48].includes(i)||(i+2*j)%7===0)return null
     const r=Math.floor(i/(2+j%3))%3
     const g=(37*i+29*j+13*r+11*i*j)%211-105
     return {j,id:j+'-'+r,quote:(i+j)%5===0?'USDC':'USDT',g,q:998*g-20000}
   })
   if([14,27,38,54].includes(i))records[i].find(Boolean).q=null
 }
 const rows=[]
 for(let i=9;i<=60;i++){
   const now=records[i], prior=[records[i-1],records[i-2]]
   if(!now||prior.includes(null)){rows.push({i,state:'invalid'});continue}
   const list=now.filter(Boolean)
   if(!list.length){rows.push({i,state:'empty'});continue}
   const picks=list.map(p=>{
      const matches=prior.map(t=>t[p.j]).filter(o=>o?.id===p.id)
      return {...p,repeat:matches.length>0,switched:matches.some(o=>o.quote!==p.quote)}
   })
   const k=picks.length
   const m=picks.filter(p=>p.repeat).length
   const common={i,k,m,picks}
   if(picks.some(p=>p.q===null)){rows.push({...common,state:'unpriced'});continue}
   // q is integer a hundred-thousandth of one percentage point.
   const gross=sum(picks.map(p=>p.g))/(100*k)
   const original=sum(picks.map(p=>p.q))/(100000*k)
   const effect=-sum(picks.filter(p=>p.repeat).map(p=>p.q))/(100000*k)
   const skip=sum(picks.filter(p=>!p.repeat).map(p=>p.q))/(100000*k)
   const benchmark=-m*original/k
   const saved=0.2*m/k
   const netShare=m*(k-m)/(k*k)
   const gap=!m||m===k?null:(mean(picks.filter(p=>!p.repeat).map(p=>p.q))-mean(picks.filter(p=>p.repeat).map(p=>p.q)))/100000
   check(Math.abs(original-(.998*gross-.2))<1e-12,'charges')
   check(Math.abs(skip-original-effect)<1e-12,'cash')
   check(Math.abs(effect-benchmark-netShare*(gap||0))<1e-12,'benchmark')
   rows.push({...common,state:'priced',gross,original,skip,effect,benchmark,saved,gap,excess:effect-benchmark})
 }
 const priced=rows.filter(r=>r.state==='priced')
 const picks=priced.flatMap(r=>r.picks)
 const report={}
 for (const field of ['gross','original','skip','effect','benchmark','saved','excess','gap'])report[field]=mean(priced.filter(r=>r[field]!=null).map(r=>r[field]))
 const states={};for (const s of ['invalid','empty','unpriced','priced'])states[s]=rows.filter(r=>r.state===s).map(r=>r.i)
 const best=priced.reduce((a,b)=>a.effect>=b.effect?a:b)
 const muted={}
 for(const id of new Set(picks.filter(p=>p.repeat).map(p=>p.id)))muted[id]=mean(priced.map(r=>r.effect+sum(r.picks.filter(p=>p.id===id&&p.repeat).map(p=>p.q))/(100000*r.k)))
 check(Math.abs(sum(Object.values(muted).map(v=>report.effect-v))-report.effect)<1e-12,'muting')
 return {
   synthetic:true,units:'All aggregate effects in percentage points. All q fields use 0.00001 of one percentage point.',
   summary:{states,starts:priced.length,picks:picks.length,repeat:picks.filter(p=>p.repeat).length,
     switches:picks.filter(p=>p.switched).length,switchesIncludingUnpriced:rows.flatMap(r=>r.picks||[]).filter(p=>p.switched).length,
     ...report,
     halves:[mean(priced.filter(r=>r.i<=34).map(r=>r.effect)),mean(priced.filter(r=>r.i>34).map(r=>r.effect))],
     best:best.i,afterBest:mean(priced.filter(r=>r!==best).map(r=>r.effect))},
   muted,groups:GROUPS,rows
 }
}

console.log(JSON.stringify(verifyFullSchedule(),null,2))
