function prove() {
  // Invented routes, returns and native marks. Every cell is an independent reset.
  // The entry test uses milli-micro-dollars. Principal and proceeds are whole micro-USDC.
  const starts=[0,100,240,360,460,600,740,840], marks=[120,122,125,124,121,128,126,123]
  const routes=[["AD",0,145],["AW",1521825,160],["BD",767350,152],
                ["BW",1521825,163],["CD",0,150],["CW",767350,151]]
  const P=723662, min=420000, fee=50000, cap=820000000
  const ok=x=>{if(!x) throw Error("Inconsistent synthetic witness")}
  const maxP=(d,e=100,extra=0)=>Math.min(P,Math.floor((cap-(d+fee)*e-extra*fee)/1000))
  const gain=(p,bp)=>Math.floor(p*bp/10000)
  function audit([name,d,bp],p,e,x,native=d+2*fee,exit="complete",earn=gain(p,bp)) {
    const used=1000*p+(d+fee)*e
    if(p<min || p>P || used>cap || native<d+2*fee || exit==="unsupportedBefore")
      return {state:"blocked", payment:0}
    if(exit!=="complete") return {state:"unresolved",payment:null,entryFee:fee*e/1000}
    const payment=1000*earn-fee*(e+x)
    const relative=1000*earn-2*fee*x
    return {name,p,requiredLamports:d+2*fee,entry:used/1000,gross:earn,
      payment:payment/1000,versusSameNativeHold:relative/1000,
      spendableVersusHold:(relative-d*x)/1000,state:"conditional"}
  }
  const table=routes.map(r=>{
    const [,d,bp]=r,p=maxP(d),z=audit(r,p,100,120)
    const firstPositive=Math.ceil(11001*10000/bp)
    ok(z.state==="conditional" && z.payment<0 && p<firstPositive)
    ok(audit(r,p+1,100,120).state==="blocked" && gain(firstPositive-1,bp)<=11000)
    ok(gain(firstPositive,bp)>11000)
    ok(audit(r,p,100,120,d+2*fee-1).state==="blocked")
    ok(audit(r,p,100,120,d+2*fee,"missingAfter").payment===null)
    return {...z,firstPositive}
  })
  const survivor=r=>!["AD","BD"].includes(r.name)
  const schedule=starts.map((t,i)=>{
    const x=marks[i], rows=routes.map(r=>audit(r,maxP(r[1]),100,x))
    const best=(key,set=rows)=>Math.max(...set.map(z=>z[key]))
    return {start:t,end:t+17,exitSOL:x,payment:best("payment"),masked:best("payment",rows.filter(survivor)),
      sameNative:best("versusSameNativeHold"),spendable:best("spendableVersusHold")}
  })
  const sum=k=>schedule.reduce((a,z)=>a+z[k],0)
  ok(sum("payment")===-1458 && sum("sameNative")===-10908 && sum("spendable")===-12068)
  ok(sum("masked")===-2034)
  const [ad,aw,bd,bw,cd,cw]=routes
  ok(maxP(aw[1])===662817 && maxP(aw[1],100,100)===657817 && maxP(aw[1],100,128)===656417)
  ok(gain(P,160)-11000===578 && audit(aw,P,100,120).state==="blocked")
  ok(audit(aw,662817,100,120).payment===-395)
  ok(audit(aw,662817,100,110).payment===105 && audit(aw,662817,100,110).versusSameNativeHold===-395)
  ok(gain(662817,bw[2])-gain(662817,bd[2])===729 && gain(662817,bw[2])-gain(P,bd[2])===-196)
  // Nonlinear response with the same high endpoint as CD. The alternate curve has no lock.
  const curve=p=>Math.floor((1500000*p+5*p*(P-p))/100000000)
  ok(curve(P)===gain(P,150) && curve(500000)===13091)
  const interior=audit(cd,500000,100,128,100000,"complete",curve(500000))
  ok(interior.versusSameNativeHold===291 && interior.payment===1691)
  const flats=[100,110].map(s=>Math.max(...routes.map(r=>audit(r,maxP(r[1],s),s,s).payment)))
  ok(flats[0]===999 && flats[1]===-1)
  // Only the two exclusions are borrowed. The synthetic table is not an observed panel.
  const meanFees=5000+50*marks.reduce((a,x)=>a+x,0)/8
  const avg=rs=>rs.reduce((a,r)=>a+r.gross,0)/rs.length
  const all=avg(table)-meanFees, available=avg(table.filter(survivor))-meanFees
  const w=[1,3,5].map(i=>table[i]), paired=table[5].gross-table[4].gross
  const pooled=avg(w)-table[4].gross
  ok(Math.abs(pooled+227/3)<1e-9 && paired===73 && available===-384)
  ok(available>all && sum("masked")<sum("payment"))
  return {synthetic:true,table,schedule,mean:sum("payment")/8,meanSameNative:sum("sameNative")/8,
    meanSpendable:sum("spendable")/8,interior,flats,
    maskIllustration:{all,available,pooled,paired,maskedBest:sum("masked")/8}}
}
console.log(JSON.stringify(prove(),null,2))
