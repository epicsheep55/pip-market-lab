"use strict";
/* Offline accounting fixture only, no I/O or providers. Rank policy is an
external own-prefix input. All fixture IDs and outcomes are artificial. */
function runSeatTests() {
  let checks=0;
  const ok=(x,msg)=>{if(!x) throw Error(msg); checks++;};
  const eq=(x,y)=>JSON.stringify(x)===JSON.stringify(y);
  const mustFail=(f,msg)=>{let failed=false;try{f()}catch(e){failed=true}ok(failed,msg);};
  const need=(x,m)=>{if(!x) throw Error(m);};
  const int=i=>Number.isSafeInteger(i)&&!Object.is(i,-0);
  const id=i=>int(i)&&i>=0&&i<=11;
  const distinct=xs=>Array.isArray(xs)&&xs.length<=12&&Array.from(xs).every(id)
    &&Array.from(xs.keys()).every(n=>Object.hasOwn(xs,n))&&new Set(xs).size===xs.length;
  function seal({run,arm,world,cycle,before,retry,visible,survivors,order,weak,blocked,offers,warning}) {
    need(int(run)&&run>=0&&["base","preview"].includes(arm),"scope");
    need(int(world)&&world>=0&&world<24 && int(cycle)&&cycle>=1&&cycle<=120,"clock key");
    need(distinct(before)&&before.length>0&&before.length<=3,"ordinary");
    need([visible,survivors,order,weak,blocked,warning].every(distinct),"index domain");
    need(retry===null||id(retry),"retry");
    need(before.concat(survivors).every(i=>visible.includes(i)),"visibility");
    need(weak.concat(blocked).every(i=>before.includes(i)),"victim");
    need(order.length===survivors.length&&order.every(i=>survivors.includes(i)),"offer order");
    const by=new Map();
    for(const x of offers){
      need(id(x.i)&&!by.has(x.i)&&int(x.age)&&int(x.version)&&x.version>=0,"identity");
      need(typeof x.clear==="boolean"&&typeof x.path==="boolean","evidence");
      by.set(x.i,x);
    }
    need(eq(visible,offers.filter(o=>o.age>=0&&o.age<=120).map(o=>o.i)),"visible order");
    const victim=blocked.concat(weak).find(i=>i!==retry);
    const sub=order.find(i=>!before.includes(i)&&i!==retry&&by.get(i).age<=90
      &&by.get(i).clear&&by.get(i).path&&!warning.includes(i));
    const out=before.map(i=>i===victim&&sub!==undefined?sub:i);
    return Object.freeze(out.map((i,j)=>Object.freeze({id:run+"/"+arm+"/"+world+"/"+cycle+"/"+(j+1),
      old:before[j], i, version:by.get(i).version, retry:i===retry})));
  }

  // A durable external store would be needed to realize this local reference.
  function audit(tickets, events) {
    const open=new Map(tickets.map(t=>[t.id,t]));
    const charges=new Map(), closed=new Map(), attempts=new Set();
    need(open.size===tickets.length,"ticket collision");
    for(const e of events){
      if(e.kind==="cancel"){
        need(open.delete(e.id),"late cancellation");
        closed.set(e.id,"cancelled");
      } else if(e.kind==="claim"){
        const t=open.get(e.id);
        need(t&&t.i===e.i&&t.version===e.version,"charge binding");
        need(typeof e.ref==="string"&&e.ref.length&&!attempts.has(e.ref),"attempt alias");
        attempts.add(e.ref);open.delete(e.id);charges.set(e.id,e.ref);
      } else {
        need(["delivered","drop","ambiguous"].includes(e.kind),"state");
        need(charges.has(e.id)&&charges.get(e.id)===e.ref&&!closed.has(e.id),"response binding");
        closed.set(e.id,e.kind);
      }
    }
    const cancel=[...closed.values()].filter(x=>x==="cancelled").length;
    const used=charges.size, pending=used+cancel-closed.size;
    need(used+open.size+cancel===tickets.length&&pending>=0,"partition");
    return {used,cancel,open:open.size,pending,idle:3-tickets.length};
  }

  // This validates complete, separately collected event lists. Completeness
  // itself cannot be derived from a count recorded by a scheduler.
  function egress(tickets,claims,wires) {
    audit(tickets,claims);
    need(claims.every(c=>c.kind==="claim"),"mixed claims");
    const byRef=new Map(claims.map(c=>[c.ref,c]));
    const wireIds=new Set();
    for(const w of wires){
      need(typeof w.wire==="string"&&w.wire&&!wireIds.has(w.wire),"wire alias");
      wireIds.add(w.wire);
      const c=byRef.get(w.ref);
      need(c&&c.id===w.id&&c.i===w.i&&c.version===w.version,"wire provenance");
      byRef.delete(w.ref);
    }
    return [...byRef.keys()];
  }

  function input(n,retry=null){
    const all=[9,0,4,10,8];
    return {run:1,arm:"preview",world:0,cycle:1,before:all.slice(0,n),retry,visible:all,survivors:all,order:all,
      blocked:[9],weak:n>1?[0]:[],warning:[],
      offers:all.map(i=>({i,version:1,age:49,clear:true,path:true}))};
  }
  const claim=(t,j)=>({kind:"claim",id:t.id,i:t.i,version:t.version,ref:"a"+j});
  const settle=(e,kind)=>({kind,id:e.id,ref:e.ref});
  let schedules=0, races=0;
  for(const n of [1,2,3]) for(const retry of [null,0,4,9,10,11]){
    const x=input(n,retry), ts=seal(x);
    ok(ts.length===n&&distinct(ts.map(t=>t.i)),"no padding");
    ok(ts.every(t=>t.retry===(t.old===retry)),"retry");
    ok(ts.filter(t=>t.i!==t.old).length<=1,"rotation");
    const charges=ts.map(claim);
    for(let code=0;code<5**n;code++){
      let ev=[], c=0, pending=0, cancel=0;
      for(let i=0;i<n;i++){
        const k=Math.floor(code/(5**i))%5, e=charges[i];
        if(k===0){ev.push({kind:"cancel",id:e.id});cancel++;continue;}
        c++;ev.push(e);
        if(k!==1)ev.push(settle(e,["","","ambiguous","drop","delivered"][k]));
        else pending++;
      }
      ok(eq(audit(ts,ev),{used:c,cancel,open:0,pending,idle:3-n}),"partition");
      for(const e of charges){mustFail(()=>audit(ts,ev.concat(e)),"replay");races++;}
      schedules++;
    }
    const e=charges[0];
    mustFail(()=>audit(ts,[{...e,i:false}]),"type alias");
    mustFail(()=>audit(ts,[{...e,version:2}]),"drift");
    mustFail(()=>audit(ts,[{...e,id:"1/preview/0/1/4"}]),"extra");
    mustFail(()=>audit(ts,[e,settle(e,"drop"),settle(e,"delivered")]),"relabel");
    if(n>1)mustFail(()=>audit(ts,[e,{...charges[1],ref:e.ref}]),"duplicate debit");
  }

  const tags=seal(input(3,0)), debits=tags.map(claim);
  const wire=(e,n)=>({id:e.id,ref:e.ref,i:e.i,version:e.version,wire:"w"+n});
  const traffic=[wire(debits[0],0),wire(debits[2],2)];
  ok(eq(egress(tags,debits,traffic),["a1"]),"unmatched debit");
  mustFail(()=>egress(tags,debits,[...traffic,wire(debits[2],3)]),"equal count hidden resend");
  mustFail(()=>egress(tags,debits,[...traffic,wire({...debits[1],version:8},1)]),"wire binding");
  mustFail(()=>egress(tags,debits,[...traffic,wire(debits[1],2)]),"duplicate wire ID");
  mustFail(()=>egress(tags,debits,[{...traffic[0],id:"1/base/0/1/1"}]),"arm crossing");
  ok(egress(tags,debits,debits.map(wire)).length===0,"complete matched dispatch");

  const x=input(2,0);
  x.survivors=[9,0,10];x.order=x.survivors;
  x.offers[3].age=90;
  ok(eq(seal(x).map(t=>t.i),[10,0]),"inclusive");
  const future={opponent:{severity:1},unobserved:{drop:true,lag:29}};
  ok(eq(seal(x),seal({...x,...future})),"noninterference");
  x.offers[3].age=91;
  ok(eq(seal(x).map(t=>t.i),[9,0]),"expired");
  x.offers[3].age=89;x.warning=[10];
  ok(eq(seal(x).map(t=>t.i),[9,0]),"adverse");
  const malformed=[{before:[9,9]},{before:[9,false]},{warning:[true]},
    {run:-0},{arm:"mix"},{before:[9,,0]},{warning:[,]},{world:24},{cycle:0},{cycle:121},{order:[9,0]},{visible:[9,0,10]}];
  for(const m of malformed)mustFail(()=>seal({...x,...m}),"malformed");
  // Same current information in arm B can conceal different A counts.
  const publicIDs=[9,0,10];
  const localCount=warned=>publicIDs.filter(i=>!warned.includes(i)).length;
  const compatible=[[],[9],[9,10]].map(localCount);
  ok(eq(compatible,[3,2,1]),"hidden state");
  const guaranteed=Math.min(...compatible);
  ok(guaranteed===1,"lower envelope");


  // This outcome toy tests the separation of a charged seat, private adverse
  // evidence and valid positive history. Epoch increments on every revision.
  function finish({picked,drop,revision,restored,late,severe,age,lag}) {
    const received=picked&&!drop;
    const epoch=12+(revision?1:0)+(restored?1:0);
    const warned=late||(received&&severe);
    const current=received&&epoch===12&&age+lag<=120;
    const eligible=current&&!warned&&age+lag<=90;
    return [Number(picked),epoch,warned,current,eligible];
  }
  const nominal={picked:true,drop:false,revision:false,restored:false,late:false,
    severe:false,age:80,lag:10};
  ok(eq(finish(nominal),[1,12,false,true,true]),"inclusive 90");
  ok(eq(finish({...nominal,lag:11}),[1,12,false,true,false]),"age split");
  ok(eq(finish({...nominal,revision:true,restored:true,severe:true}),
    [1,14,true,false,false]),"intervening revision and severity");
  ok(eq(finish({...nominal,picked:false,revision:true,severe:true}),
    [0,13,false,false,false]),"public unchosen event");
  ok(eq(finish({...nominal,picked:false,late:true}),[0,12,true,false,false]),"public alert");

  // Whole-path costs require shared state and unchanged later seats too.
  for(const z of [2,5]){
    const oldMain=z+1, newMain=z, reserve=1;
    const ordinary=oldMain+reserve;
    const uncached=newMain+2+reserve, shared=newMain+reserve;
    ok(newMain<oldMain&&uncached>ordinary,"cheaper seat, more calls");
    ok(shared===ordinary-1,"same future cache");
  }

  // Compare every three-cycle schedule against all pairs of feasible paths.
  // This is a finite, synthetic uncertainty set, never a forecast.
  const paths=Array.from({length:27},(_,i)=>[1+i%3,1+Math.floor(i/3)%3,1+Math.floor(i/9)]);
  const cumulative=p=>p.map((_,t)=>p.slice(0,t+1).reduce((a,b)=>a+b,0));
  const bounded=(p,b)=>p.every((n,i)=>n<=b[i]);
  const envelope=states=>states[0].map((_,j)=>Math.min(...states.map(s=>s[j])));
  const examples=[[1,3,1],[3,1,3]];
  ok(eq(envelope(examples),[1,1,1]),"same-cycle lower envelope");
  ok(eq(envelope(examples.map(cumulative)),[1,4,5]),"cumulative lower envelope");
  ok(eq(envelope(examples.concat([[1,1,3]]).map(cumulative)),[1,2,5]),"third-path risk");
  let allThree=0, pathCases=0, prefixOnly=0, terminalOnly=0;
  for(let i=0;i<paths.length;i++)for(let j=i;j<paths.length;j++){
    const hidden=[paths[i],paths[j]];
    const each=envelope(hidden), prefix=envelope(hidden.map(cumulative));
    for(const p of paths){
      const c=cumulative(p);
      const checksEach=hidden.every(h=>bounded(p,h));
      const checksPrefix=hidden.every(h=>bounded(c,cumulative(h)));
      ok(checksEach===bounded(p,each)&&checksPrefix===bounded(c,prefix),"robust bound");
      ok((!checksEach||checksPrefix)&&(!checksPrefix||c[2]<=prefix[2]),"nested guarantees");
      if(checksEach)allThree++;
      if(checksPrefix&&!checksEach)prefixOnly++;
      if(!checksPrefix&&c[2]<=prefix[2])terminalOnly++;
      pathCases++;
    }
  }
  for(const r of [0,1]){
    let count=0;
    for(const p of paths)for(const h of paths) {
      const lower=envelope([[r,r,r],h]);
      if(bounded(p,lower))count++;
    }
    ok(count===27*r,"cancellable floor");
  }
  ok(allThree===1480&&prefixOnly===1499&&terminalOnly===1540&&pathCases===10206,
    "independent triangular count");
  return {allThree,pathCases,prefixOnly,terminalOnly,checks,schedules,rejectedReplays:races,compatibleCounts:compatible,guaranteed};
}
if(typeof module!=="undefined")module.exports=runSeatTests;
