// Independent transcription of the 19 handoff cash rows only.
// Quote ask and exit bid share a common scale within each tuple.
function reviewCashRows(){
 const slots=[
  [['BNB',10,4671,4668],['NEAR',10,2242,2242],['ENA',10,1288,1290],['TAO',11,1867,1877],['ZEC',10,8084,8066]],
  [['BNB',10,4664,4647],['TAO',11,1868,1855]],
  [['UNI',10,4488,4489],['TAO',10,1856,1841],['LTC',11,4205,4204]],
  [['BNB',11,4659,4659],['SKY',10,4399,4406],['TAO',10,1843,1823],['LTC',12,4207,4219]],
  [['UNI',10,4501,4493],['TAO',10,1819,1831],['LTC',10,4217,4187]],
  [['UNI',11,4497,4527],['TAO',11,1836,1863]]
 ]
 const check=(p,msg)=>{if(!p)throw Error(msg)}
 const sum=xs=>xs.reduce((a,b)=>a+b,0),mean=xs=>sum(xs)/xs.length
 const rows=slots.map(slot=>slot.map(([key,yes,a,b])=>{
    const net=(499*b-500*a)/(5*a)
    const gross=(b-a)*100/a
    const stress=(199*b-200*a)/(2*a)
    check(Math.abs(net-.998*gross+.2)<1e-12,'fee')
    return {key,yes,net,gross,stress,w:1/(slots.length*slot.length)}
 }))
 const aggregate=field=>rows.map(start=>mean(start.map(x=>x[field])))
 const gross=aggregate('gross'),net=aggregate('net'),stress=aggregate('stress')
 const flat=rows.flat()
 const weights={}
 for(const row of flat){
   const rec=weights[row.key]??={n:0,weight:0,contribution:0}
   rec.n++
   rec.weight+=row.w
   rec.contribution+=row.w*row.net
 }
 check(Math.abs(sum(Object.values(weights).map(x=>x.weight))-1)<1e-12,'weights')
 check(Math.abs(sum(Object.values(weights).map(x=>x.contribution))-mean(net))<1e-12,'contributions')
 check(Math.abs(mean(net.slice(0,4))+.4194383565)<1e-9,'04')
 check(Math.abs(mean(net.slice(0,5))+.3908161837)<1e-9,'05')
 check(Math.abs(mean(net)+.1812281)<1e-7,'06')
 const feeBP=10000*mean(gross)/(100+mean(gross))
 check(Math.abs((100+mean(gross))*(1-feeBP/10000)-100)<1e-12,'breakeven')
 return {units:'percentage points except fee_bp. Released price observations, no size or fill inference.',
  starts:slots.length,leaders:flat.length,net_positive:flat.filter(r=>r.net>0).length,
  net_positive_starts:net.filter(r=>r>0).length,weights,fee_bp:feeBP,
  gross:mean(gross),net:mean(net),stress:mean(stress),by_start:{gross,net,stress}}
}

console.log(JSON.stringify(reviewCashRows(),null,2))
