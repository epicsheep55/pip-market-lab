"use strict";
/* Closed synthetic exercise. There are no parameters or real ledgers.
   WeakSet membership represents a test-only trusted ingress boundary.
   No payload field, public market record or clock grants this membership. */
function settlementControls(){
  const receipts=new WeakSet(),marks=new WeakSet();
  function attested(id,n,at,seen,kind,...args){
    const row=Object.freeze({id,n,at,seen,operation:"demo",lot:"fiction",
      kind,args:Object.freeze(args)});
    receipts.add(row);return row;
  }
  function quote(id,at,seen,kind="BID"){
    const row=Object.freeze({id,at,seen,kind,operation:"demo",lot:"fiction"});
    marks.add(row);return row;
  }
  let checks=0;
  const eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  const assert=(v,n)=>{if(!v)throw Error(n);checks++;};
  const valid=(v,n)=>{if(!v)throw Error(n);};
  const uint=s=>typeof s==="string"&&/^(0|[1-9][0-9]{0,19})$/.test(s)&&BigInt(s)<2n**64n;
  function fold(stream,cut,ordinal=Infinity) {
    const ids=new Map(),effects=new Map(),order=new Map();
    let conflict=false,latest=null,late=false;
    for(const r of stream){
      if(marks.has(r)){
        if(r.at<=r.seen&&r.seen<=cut)latest=Math.max(latest??0,r.at);
        continue;
      }
      if(!receipts.has(r)||r.seen>cut||r.at>cut||r.n>ordinal)continue;
      valid(Number.isSafeInteger(r.n)&&r.n>=1&&Number.isSafeInteger(r.at)&&
            Number.isSafeInteger(r.seen)&&r.at<=r.seen,"chronology");
      valid(r.operation==="demo"&&r.lot==="fiction","scope");
      const k=r.kind,a=r.args,signature=JSON.stringify(r);
      if(ids.has(r.id)){conflict ||= ids.get(r.id)!==signature;continue;}
      if(order.has(r.n)){conflict=true;continue;}
      const empty=["NO_ACTION","PRE_FAILURE","ACK","TIMEOUT","FAIL","BILL_PENDING","ISSUE"];
      const paired=["FILL","CREDIT"];
      valid((empty.includes(k)&&a.length===0)||
            (k==="BILL"&&a.length===1&&uint(a[0]))||
            (paired.includes(k)&&a.length===2&&a.every(v=>uint(v)&&v!=="0")),"shape");
      ids.set(r.id,signature);order.set(r.n,r.id);
      if(k==="ISSUE")conflict=true;
      const effect=k==="FILL"||k==="FAIL"?"TERMINAL":k;
      const claim=[k,r.at,...a];
      if(effects.has(effect)&&!eq(effects.get(effect),claim))conflict=true;
      else effects.set(effect,claim);
      if(r.seen>r.at+10)late=true;
    }
    const has=k=>effects.has(k),get=k=>effects.get(k);
    const terminal=get("TERMINAL"),credit=get("CREDIT"),bill=get("BILL");
    const sent=has("ACK"),skipped=has("NO_ACTION"),local=has("PRE_FAILURE");
    const failed=terminal?.[0]==="FAIL",sold=terminal?.[0]==="FILL";
    if((skipped||local)&&(sent||terminal||credit||bill||has("BILL_PENDING")||
        has("TIMEOUT")||(skipped&&local)))conflict=true;
    if(failed&&credit)conflict=true;
    if((sold&&BigInt(terminal[2])>5n)||(credit&&BigInt(credit[2])>5n))conflict=true;
    if(sold&&credit&&(!eq(terminal.slice(2),credit.slice(2))||credit[1]<terminal[1]))conflict=true;
    if(terminal&&sent&&terminal[1]<get("ACK")[1])conflict=true;
    const full=sold&&terminal[2]==="5";
    const fee=bill?.[2]??null;
    let state;
    if(conflict)state="DISPUTED";
    else if(skipped)state="NO_ACTION";
    else if(local)state="PRE_DISPATCH_FAILURE";
    else if(!sent)state=has("TIMEOUT")?"UNKNOWN_DELIVERY":"UNVERIFIED";
    else if(!terminal)state="UNKNOWN_COMPLETION";
    else if(failed)state=fee===null?"FAILURE_COST_UNKNOWN":fee==="0"?"FAILED_ZERO":"FAILED_BILLED";
    else if(!credit)state="CREDIT_PENDING";
    else if(!full)state="PARTIAL_SALE";
    else if(!bill)state="CREDIT_COST_UNKNOWN";
    else state="FULL_SALE";
    const net=state==="FULL_SALE"?String(BigInt(credit[3])-BigInt(fee)):
      state==="FAILED_BILLED"||state==="FAILED_ZERO"?String(-BigInt(fee)):null;
    return {market:latest===null?"ABSENT":cut-latest>60?"STALE":"CURRENT",
      ledger:{state,late,fee:conflict?null:fee,observedCredit:credit?.[3]??null,
        net,receiptCount:ids.size}};
  }
  const ack=attested("a",1,100,100,"ACK");
  const timeout=attested("t",2,105,105,"TIMEOUT");
  const fill=attested("f",3,110,130,"FILL","5","39");
  const credit=attested("c",4,120,140,"CREDIT","5","39");
  const fee=attested("b",5,115,140,"BILL","2");
  const failure=attested("x",6,110,150,"FAIL");
  const mark=quote("c",75,76);
  const successful=[ack,timeout,fill,credit,fee];
  const sale=fold(successful,140).ledger;
  assert(sale.state==="FULL_SALE"&&sale.net==="37"&&sale.late,"complete");
  assert(fold([mark],140).ledger.state==="UNVERIFIED","market cannot fill");
  assert(fold([mark,...successful],140).market==="STALE","separate stale market");
  assert(fold([mark,...successful],135).market==="CURRENT","inclusive age");
  assert(fold(successful,129).ledger.state==="UNKNOWN_COMPLETION","late unknown");
  assert(fold(successful,130).ledger.state==="CREDIT_PENDING","execution is not credit");
  assert(fold(successful,140,4).ledger.state==="CREDIT_COST_UNKNOWN","missing debit");
  assert(fold([timeout],140).ledger.state==="UNKNOWN_DELIVERY","delivery unknown");
  assert(fold([attested("n",1,80,80,"NO_ACTION")],100).ledger.state==="NO_ACTION","known skip");
  const technical=attested("p",7,99,99,"PRE_FAILURE");
  assert(fold([technical],100).ledger.state==="PRE_DISPATCH_FAILURE","local failure");
  assert(fold([technical,ack],100).ledger.state==="DISPUTED","contradictory provenance");
  const failed=[ack,failure,fee];
  const billedPending=attested("pending",9,132,132,"BILL_PENDING");
  assert(fold([ack,failure,billedPending],155).ledger.state==="FAILURE_COST_UNKNOWN",
         "billed but unquantified");
  assert(fold([...failed,billedPending],155).ledger.net==="-2","bill refined once");
  assert(fold([ack,failure,credit,fee],155).ledger.state==="DISPUTED","failed credited");
  assert(fold([ack,attested("alias",1,112,112,"FAIL")],155).ledger.state==="DISPUTED","ordinal");
  assert(eq(fold([fee,credit,timeout,ack,fill],150).ledger,sale),"physical order");
  assert(fold([ack,credit,fee],150).ledger.net===null,"no independent finality");
  assert(fold(failed,150).ledger.net==="-2","billed failure");
  assert(fold([ack,failure],150).ledger.state==="FAILURE_COST_UNKNOWN","failure fee unknown");
  assert(fold([ack,failure,attested("z",8,130,140,"BILL","0")],150).ledger.net==="0","known zero");
  assert(fold([ack,fee],150).ledger.state==="UNKNOWN_COMPLETION","charge does not prove sale");
  assert(eq(fold([...successful,credit,fee,ack],140).ledger,sale),"idempotent");
  const mirror=attested("c2",7,120,140,"CREDIT","5","39");
  assert(fold([...successful,mirror],140).ledger.net==="37","mirror not posted twice");
  const lateConflict=attested("f2",8,110,155,"FILL","5","38");
  const trace=[...successful,lateConflict];
  assert(eq(fold(trace,140).ledger,sale),"frozen prior cut");
  assert(fold(trace,155).ledger.state==="DISPUTED"&&fold(trace,155).ledger.net===null,
         "changed primary claim");
  assert(fold(trace,155).ledger.observedCredit==="39","independent receipt retained");
  assert(fold([...successful,failure],150).ledger.state==="DISPUTED","two final states");
  const swap=attested("c",8,120,145,"CREDIT","5","40");
  assert(fold([...successful,swap],150).ledger.state==="DISPUTED","changed receipt ID");
  const partial=[ack,fee,attested("part",7,110,110,"FILL","4","31"),
    attested("pay",8,120,120,"CREDIT","4","31")];
  assert(fold(partial,140).ledger.state==="PARTIAL_SALE","no full-lot credit");
  assert(fold([ack,attested("bad",8,120,120,"FILL","6","45")],140).ledger.state===
         "DISPUTED","overdelivery");
  for(const v of ["01",null,1,true,"-1","1e2","18446744073709551616"]){
    let refused=false;
    try{fold([ack,attested("bad",7,130,130,"BILL",v)],140);}catch(e){refused=e.message==="shape";}
    assert(refused,"typed bill");
  }
  // Ingress is intentionally inaccessible to public fixtures. Even an exact
  // structural clone of an authorized settlement event has no effect.
  assert(fold([ack,{...fill},{...credit},{...fee}],140).ledger.state==="UNKNOWN_COMPLETION",
         "no authority by shape");
  let permutations=0;
  function place(prefix,left){
    if(!left.length){
      if(prefix.indexOf(fill)>prefix.indexOf(failure))return;
      for(const cut of [110,130,150,500]){
        assert(eq(fold([ack,...prefix],cut).ledger,fold([ack,fill,failure],cut).ledger),
               "public mutation reached private state");
      }
      permutations++;return;
    }
    left.forEach((v,j)=>place([...prefix,v],left.filter((_,k)=>k!==j)));
  }
  place([],[fill,failure,quote("f",80,80,"FILL"),quote("x",120,120,"FAIL"),quote("c",470,480,"CREDIT")]);
  assert(permutations===60,"all order-preserving interleavings");
  let consistent=0,supported=0,creditOnly=0;
  for(let mask=0;mask<64;mask++){
    const [A,F,C,B,D,Q]=[1,2,4,8,16,32].map(k=>Boolean(mask&k));
    if((F&&!A)||((C||B)&&!F))continue;
    consistent++;
    const events=[];
    if(A)events.push(ack);
    if(F)events.push(fill);
    if(C)events.push(credit);
    if(B)events.push(fee);
    if(D)events.push(attested("issue",8,140,140,"ISSUE"));
    if(Q)events.push(mark);
    const r=fold(events,150).ledger;
    assert((r.state==="FULL_SALE")===(A&&F&&C&&B&&!D),"final-sale truth table");
    supported+=Number(r.state==="FULL_SALE");
    creditOnly+=Number(r.state==="CREDIT_COST_UNKNOWN");
  }
  assert(consistent===24&&supported===2&&creditOnly===2,"finite oracle");
  return {scope:"synthetic-only",checks,permutations,validFlagRows:consistent,supported,creditOnly};
}
if(typeof module!=="undefined")module.exports=settlementControls;
