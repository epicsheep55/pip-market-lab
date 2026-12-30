// Pure synthetic accounting examples. No imports, input files or network.
// Each event is an assumed proved component, except announcements and observations.
// One opening, one terminal attempt, no retries. A separate exit hold is required.
const U=7667100n,N=10000000n,P=723662n,D=1521825n,F=50000n,T=419999n;
const scale=100000n,mark=6129n,cap=820000n*scale;
const cost=P*scale+(D+F)*mark;
function must(v,msg='bad synthetic evidence'){if(!v) throw Error(msg);}
function journal(events,cut=Infinity){
  let current='idle',sold=0n,acquired=0n,claim=0n,credit=0n;
  let uh=0n,nh=0n,res=0n,spent=0n,lock=0n,paid=0n;
  const unique=new Map();
  for(const [id,kind,seq,known,v=0n] of events){
    must(Number.isSafeInteger(seq)&&Number.isSafeInteger(known)&&known>=seq);
    if(known>cut)continue;
    must(typeof id==='string'&&id&&typeof v==='bigint'&&v>=0n);
    const prior=unique.get(id);
    if(prior){
      must(prior.kind===kind&&prior.seq===seq&&prior.v===v,'conflicting component evidence');
    }else unique.set(id,{kind,seq,v});
  }
  let prev=-1;
  for(const {kind,seq,v} of [...unique.values()].sort((a,b)=>a.seq-b.seq)){
    must(seq>prev,'ambiguous canonical order'); prev=seq;
    switch(kind){
    case 'intent': case 'timeout': case 'dropped-label':
    case 'unpriced': case 'unsupported-sale': case 'late-preview':
      break; // None establishes a debit, cancellation, claim or free balance.
    case 'hold':
      must(current==='idle'&&cost<=cap&&U>=P&&N>=D+2n*F);
      uh=P; nh=D+F; res=F; current='held'; break;
    case 'entry-no-effect':
      must(current==='held'); uh=nh=res=0n;current='cancelled';break;
    case 'entry-billed':
      must(current==='held'&&v===F);
      nh-=v;paid+=v;current='entry effects pending';break;
    case 'entry-reverted':
      must(current==='entry effects pending');
      uh=nh=res=0n;current='paid failed entry';break;
    case 'entry-delivered':
      must(current==='entry effects pending'&&v===T);
      spent+=uh;uh=0n;lock+=nh;nh=0n;acquired=v;current='inventory';break;
    case 'exit-billed':
      must(current==='inventory'&&v===F&&res===v);
      paid+=v;res=0n;current='exit effects pending';break;
    case 'exit-reverted':
      must(current==='exit effects pending');
      current='paid failed exit';break;
    case 'sale-debit':
      must(current==='exit effects pending'&&v>0n&&v<=acquired);
      sold=v;current='remittance unknown';break;
    case 'confirmed-net-claim':
      must(current==='remittance unknown');
      claim=v;current=v>0n?'credit pending':'remitted';break;
    case 'settled-credit':
      must(current==='credit pending'&&v>0n&&credit+v<=claim);
      credit+=v;
      if(credit===claim)current='remitted';
      break;
    case 'proved-full-return':
      // Separate synthetic evidence of an owner credit. No fee is assumed for
      // this isolated transfer. Do not infer a return from sale completion.
      must(lock===D&&v===D&&sold===acquired);
      lock=0n;break;
    default: throw Error('unknown state transition');
    }
    must(uh+spent<=U+credit&&paid+nh+res+lock<=N);
    must(uh>=0n&&nh>=0n&&res>=0n&&sold<=acquired&&credit<=claim);
  }
  const freeU=U+credit-spent-uh, freeN=N-paid-lock-res-nh;
  const qty=acquired-sold;
  must(freeU+uh+spent===U+credit);
  must(freeN+paid+lock+res+nh===N);
  return {current,freeU,freeN,heldU:uh,heldN:res+nh,paid,lock,qty,
    claimPending:claim-credit,credit,
    // Funds available compared with the beginning, not trade profit.
    freeChange:(freeU-U)*scale+(freeN-N)*mark};
}
// seq gives authoritative order. known gives the first report time.
// These invented timestamps are unitless and unrelated to market times.
const event=(kind,t,v=0n,known=t,id=kind)=>[id,kind,t,known,v];
const announced=event('intent',1), held=event('hold',2), noise=event('timeout',3);
const eb=event('entry-billed',4,F), fill=event('entry-delivered',5,T);
const buy=[announced,held,noise,eb,fill];
const xb=event('exit-billed',6,F), debit=event('sale-debit',7,T);
const claim=event('confirmed-net-claim',8,823064n);
const waiting=[...buy,xb,debit,claim];
const creditA=event('settled-credit',9,729791n,11,'part1');
const creditB=event('settled-credit',10,93273n,14,'part2');
const full=[...waiting,creditA,creditB];
const rel=event('proved-full-return',15,D);
let n=0;
function equal(actual,reference){must(actual===reference,String(actual)+' vs '+String(reference));n++;}
function check(events,want,cut){
  const out=journal(events,cut);
  for(const [key,expected] of Object.entries(want))equal(out[key],expected);
}
function reject(events){let failed=false;try{journal(events);}catch{failed=true;}equal(failed,true);}
equal(cap-cost,84575n);
equal((cap-cost)/mark,13n);
equal(cost+F*mark-cap,306365425n);
check([announced],{freeU:U,freeN:N,paid:0n});
const ambiguous=[announced,held,noise,event('dropped-label',4)];
check(ambiguous,{freeU:6943438n,freeN:8378175n,paid:0n,heldU:P,heldN:D+2n*F,lock:0n});
check([...ambiguous,event('entry-no-effect',5)],{freeU:U,freeN:N,paid:0n,heldU:0n,heldN:0n});
check([held,eb],{freeU:6943438n,freeN:8378175n,paid:F,heldU:P,heldN:D+F,lock:0n});
check([held,eb,event('entry-reverted',5)],{freeU:U,freeN:9950000n,paid:F,heldN:0n,qty:0n});
check(buy,{freeU:6943438n,freeN:8378175n,heldN:F,lock:D,qty:T,paid:F});
check([...buy,event('unsupported-sale',6)],{qty:T,paid:F,heldN:F,credit:0n});
check([...buy,xb,event('exit-reverted',7)],{freeU:6943438n,freeN:8378175n,heldN:0n,paid:2n*F,qty:T,credit:0n});
check([...buy,xb,debit],{current:'remittance unknown',qty:0n,credit:0n,lock:D});
check(waiting,{freeU:6943438n,freeN:8378175n,paid:2n*F,heldN:0n,lock:D,qty:0n,claimPending:823064n});
check(full,{credit:0n,claimPending:823064n},10);
check(full,{freeU:7673229n,credit:729791n,claimPending:93273n,freeChange:-9327265425n},11);
check(full,{freeU:7766502n,paid:2n*F,credit:823064n,qty:0n,claimPending:0n,freeChange:34575n});
check([...full,rel],{freeU:7766502n,freeN:9900000n,lock:0n,paid:2n*F});
check([...full,creditB,eb,xb,claim].reverse(),{freeChange:34575n,paid:2n*F,credit:823064n});
const partial=[...buy,xb,event('sale-debit',7,419900n),claim,creditA,creditB];
check(partial,{freeChange:34575n,qty:99n,claimPending:0n,lock:D});
reject([...partial,rel]);
reject([...full,event('settled-credit',11,1n,15,'part3')]);
reject([...full,event('entry-billed',4,F+1n)]);
reject([...full,rel,event('proved-full-return',16,D,16,'return2')]);
reject([...buy,event('entry-no-effect',6)]);
reject([held,eb,event('entry-reverted',5),xb]);
reject([...buy,xb,event('sale-debit',7,T+1n)]);
reject([...buy,xb,claim]);
reject([...waiting,event('settled-credit',9,823065n)]);
reject([held,event('entry-billed',3,F-1n)]);
reject([...buy,xb,event('exit-reverted',7),event('sale-debit',8,T)]);
reject([...buy,xb,event('unpriced',6)]);
const need=D+2n*F;
equal(2n*need,3243650n);equal(2n*need+F,3293650n);equal(need+2n*F,1721825n);
console.log(n+' synthetic assertions passed. No real orders or balances.');
