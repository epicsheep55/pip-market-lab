// Pass the offline illustration source to this function. Inputs and tests are fictional.
function checkIllustration(html) {
  "use strict";
  const needs=["Review blocked · No path selected","fictional units","800,000 U","1,000 V","20,000 W","1,005 V","0.5% of the direct output","0 of 2 complete","Direct only","Via W only","2 of 2 recorded · No comparison","1 of 1 comparable","19,999 W","10,000 N already held","10,001 N","Free after reservation</dt><dd>0 N","820,001 U equivalent","799,999 U","799,600 U","813,600 U equivalent","20,400 U","single 0.05% deduction","No deposit release is assumed","default-src 'none'","@media print","summary:focus-visible","lang=\"en\""];
  let tests=0;
  function assert(condition, label) {if(!condition) throw Error(label);tests++}
  function valid(s) {return needs.every(t=>s.includes(t)) && !/https?:|url\(|@import|<\/?(?:form|script|button|a|input|select|object|img|iframe|link)\b|(?:src|href)=/i.test(s)}
  assert(valid(html),"disclosures");
  for(const t of needs)assert(!valid(html.split(t).join("omitted")),t);
  for(const t of ["script","button","img","input","form"])assert(!valid(html+"<"+t+">"),"static");
  function paths(direct,via,sameState=true,delivered=20000) {
    const endpoint=delivered===20000?via:null;
    const count=Number(direct!==null)+Number(endpoint!==null);
    const paired=count===2&&sameState;
    const gap=paired?endpoint-direct:null;
    return [count,Number(paired),gap,paired&&direct!==0?gap/direct:null,"review blocked"];
  }
  const cases=[
    [[null,null],[0,0,null,null]], [[1000,null],[1,0,null,null]],
    [[null,1005],[1,0,null,null]], [[1000,1005,false],[2,0,null,null]],
    [[1000,1005,true,19999],[1,0,null,null]], [[1000,1005,true,null],[1,0,null,null]],
    [[1000,1005],[2,1,5,0.005]], [[0,1005],[2,1,1005,null]], [[1000,0],[2,1,-1000,-1]]
  ];
  for(const [args,expected] of cases)assert(JSON.stringify(paths(...args))===JSON.stringify([...expected,"review blocked"]),"coverage");
  function funding(u,n,lock,rate,extra=0) {
    const required=lock===null?null:3000+lock;
    const principalOK=u>=800000+extra;
    const nativeOK=required===null?null:n>=required;
    const capOK=required===null||rate===null?null:800000+extra+required*rate<=820000;
    return [principalOK,nativeOK,capOK];
  }
  for(const [args,expected] of [
    [[800000,10000,7000,2],[true,true,true]],[[800000,10000,7001,2],[true,false,false]],
    [[800000,10000,7000,2,1],[false,true,false]],[[799999,10000,7000,2],[false,true,true]],
    [[820000,0,7000,2],[true,false,true]],[[800000,10000,null,2],[true,null,null]],
    [[800000,10000,7000,null],[true,true,null]]
  ])assert(JSON.stringify(funding(...args))===JSON.stringify(expected),"funding");
  const netSale=800000-800000/2000;
  assert(netSale===799600,"hypothetical proceeds");
  assert(netSale+7000*2===813600&&820000-netSale===20400,"locked vs spendable");
  assert(20000-2*7000===6000&&6000+400===6400,"fee incidence");
  return tests;
}
