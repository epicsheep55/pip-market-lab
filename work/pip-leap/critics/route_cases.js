function routeAuditCases() {
  // Synthetic only, integer units 10^-12 USD at par. No data access.
  const f={source:159,seen:159,expiry:164,mint:"A",chain:"S",amount:95000000n,
     principal:723662n,proceeds:700064n,permission:true,dispute:false}
  function classify(x,t) {
    // Original synthetic public data valid 50 to 170, buy valid 150 to 160.
    if(t<150||t>=160||x.source>x.seen||x.seen>t||t>=x.expiry||x.dispute)return "timing unresolved"
    if(x.mint!=="A"||x.chain!=="S")return "identity unresolved"
    if(x.amount!==95000000n)return "amount mismatch"
    const cost=x.principal*1000000n+1571825n*61290n
    if(cost>820000000000n)return "over cap"
    if(x.permission!==true)return "blocked"
    if(100n*(x.proceeds*1000000n-50000n*61290n)<=85n*cost)return "opening fails"
    return "illustration only"
  }
  let checks=0
  function test(patch,want,t=159){
    if(classify({...f,...patch},t)!==want)throw Error(want)
    checks++
  }
  test({},"illustration only")
  test({mint:"B"},"identity unresolved")
  test({chain:"X"},"identity unresolved")
  test({seen:161},"timing unresolved",161)
  test({},"timing unresolved",160)
  test({},"timing unresolved",158)
  test({dispute:true},"timing unresolved")
  test({permission:false},"blocked")
  test({permission:null},"blocked")
  test({principal:723663n},"over cap")
  for(const amount of [95000001n,94999999n])test({amount},"amount mismatch")
  for(const proceeds of [700063n,674500n])test({proceeds},"opening fails")
  const extrema=[]
  // For sets sized 10,9,8 among 12 flags, the first two share 7,8 or 9.
  for(let common=7;common<=9;common++)for(let bits=0;bits<4096;bits++){
    if(bits.toString(2).split("1").length!==9)continue
    extrema.push((bits&((1<<common)-1)).toString(2).split("1").length-1)
  }
  if(Math.min(...extrema)!==3||Math.max(...extrema)!==8)throw Error("marginal bounds")
  return {checks,syntheticTriples:extrema.length,intersection:[3,8],illustrativeOnly:true}
}
console.log(JSON.stringify(routeAuditCases(),null,2))
