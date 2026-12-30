"use strict";
function testSchedule(audit) {
  const raw=JSON.stringify,eq=(a,b)=>raw(a)===raw(b);
  let checks=0;
  function ok(x,n){if(!x)throw Error(n);checks++;}
  function reject(f,n){
    try{f();}catch(e){ok(e.message===n,"expected "+n+" but got "+e.message);return;}
    throw Error("accepted "+n);
  }
  const markets=["X","Y"];
  const roles=[];
  for(const [i,j] of [["A","A"],["A","B"],["A","C"],["C","C"]])
    for(const k of markets) roles.push([i+j+k,i===j?[[i,k]]:[[i,k],[j,k]]]);
  const plan=["Study70",markets,[["A","pA"],["B","pB"],["C","pC"]],roles,true];
  const atomic=[...plan.slice(0,4),false];
  const line=(n,s,op)=>["Study70",n,"e"+n,s,"p"+s,op];
  const frame=(j,x="OBSERVED",y="OBSERVED")=>
    ["FRAME",j,"r"+j,"18446744073709551615",900+j,[["X",x],["Y",y]]];
  const seal=(n,s,out,cut=20,index=null)=>line(n,s,["SEAL",cut,out,index]);
  const incident=(n,s,original,k)=>line(n,s,["ISSUE",original,k,"evidence"]);
  const late=(n,s,original,receipt="other",at=25)=>line(n,s,["LATE",original,at,receipt]);
  // Tests mint an independent allow-list. Production callers must authenticate it.
  const trust=(p,rows)=>{
    const allow=new Set(rows.map(raw)),pinned=raw(p);
    return (cfg,msg)=>cfg===pinned&&allow.has(msg);
  };
  const run=(rows,p=plan,n=rows.length,allow=trust(p,rows))=>
    audit(raw(p),rows.map(raw),allow,n);
  const count=(out,k)=>out.uses.filter(r=>r[k]).length;
  const show=out=>out.ledger.flatMap(s=>s.markets.map(m=>m[2]));
  const rows=[line(1,"A",["ANNOUNCE","index"]),seal(2,"A",frame(1),20,"index"),
    seal(3,"B",["NO_BANK",2,"r2"]),line(4,"C",["ANNOUNCE","index2"]),
    seal(5,"C",frame(3,"OBSERVED","INVALID"),20,"index2"),incident(6,"A","e2","X")];
  // Independent six-cell oracle by ordered prefix. Distinguish index from closure.
  const [U,P,V,N,I,D]=["UNRELEASED","ANNOUNCED","OBSERVED","NO_BANK","INVALID","DISPUTED"];
  const expected=[[U,U,U,U,U,U],[P,P,U,U,U,U],[V,V,U,U,U,U],[V,V,N,N,U,U],
                  [V,V,N,N,P,P],[V,V,N,N,V,I],[D,V,N,N,V,I]];
  for(let j=0;j<=6;j++){
    const t=run(rows.slice(0,j));
    ok(eq(show(t),expected[j]),"prefix "+j);
    ok(count(t,"current")===[0,0,2,2,2,4,2][j],"verified exposure");
    ok(count(t,"original")===[0,0,2,2,2,4,4][j],"frozen exposure");
  }
  const full=run(rows);
  ok(Object.isFrozen(full.uses[0].verified)&&Object.isFrozen(full.accepted),"frozen");
  ok(count(run(rows,atomic),"current")===1,"common bank scope");
  ok(full.ledger[0].markets[0][1]===V,"original survives dispute");
  ok(eq(run([...rows,rows[1]],plan,6),full),"retry after newer head");
  reject(()=>run([rows[0],seal(2,"A",frame(1),20,"wrong-index")]),"announcement binding");
  const removeLast=rows.slice(0,-1);
  reject(()=>run(removeLast,plan,6,trust(plan,rows)),"incomplete frontier");
  reject(()=>run([...rows,incident(7,"B","e3","X")],plan,7,trust(plan,rows)),"authority");
  const injected=JSON.parse(raw(plan));injected[3].push(["extra",[["A","Y"]]]);
  reject(()=>run(rows,injected,6,trust(plan,rows)),"authority");
  reject(()=>run([seal(2,"B",frame(2)),seal(1,"A",frame(1))]),"publication gap or reorder");
  reject(()=>run([rows[0],line(1,"A",["ANNOUNCE","modified"])],plan,1),"conflicting event ID");
  reject(()=>run([rows[0],rows[1],incident(3,"B","e2","ALL")]),"unbound incident");
  reject(()=>run([seal(1,"A",frame(1)),seal(2,"B",frame(1))]),"receipt reused");
  const rebind=seal(1,"A",frame(1));rebind[4]="pB";
  reject(()=>run([rebind]),"identity");
  const captured=seal(1,"A",frame(1));
  reject(()=>run([captured,late(2,"A","e1"),late(3,"A","e1")]),"late receipt reused");
  const first=run([captured]);
  const later=run([captured,late(2,"A","e1")]);
  ok(eq(first.uses,later.uses)&&later.ledger[0].late.length===1,"late audit only");
  reject(()=>run([captured,line(2,"A",["LATE","e1",20,"other"])]),"late receipt");
  reject(()=>run([seal(1,"A",frame(21))]),"receipt order");
  reject(()=>run([seal(1,"A",["NO_BANK",1,"r1","42"])]),"terminal branch");
  reject(()=>run([seal(1,"A",["ABSENT","unjustified"])]),"absence branch");
  const broken=frame(1);broken[5][1][0]="X";
  reject(()=>run([seal(1,"A",broken)]),"market roster");
  for(const v of [true,0,"0","09","18446744073709551616","-1",null]){
    const f=frame(1);f[3]=v;
    reject(()=>run([seal(1,"A",f)]),"bank");
  }
  for(const t of [true,null,-1,0,9007199254740992]){
    const f=frame(1);f[4]=t;
    reject(()=>run([seal(1,"A",f)]),"bank");
  }
  const allowed=()=>true;
  reject(()=>audit(raw(plan),[raw(captured).replace("901","901.0")],allowed,1),"noncanonical");
  reject(()=>audit(raw(plan),[raw(captured).replace("901","9.01e2")],allowed,1),"noncanonical");
  const local=run([seal(1,"A",frame(1,"UNAVAILABLE","UNSUPPORTED"))]);
  ok(eq(show(local).slice(0,2),["UNAVAILABLE","UNSUPPORTED"]),"distinct local failures");
  const pre=run([seal(1,"A",[D,1,"conflict"])]);
  ok(eq(show(pre).slice(0,2),[D,D]),"preexisting conflict");
  const common=run([seal(1,"A",[N,1,"n"]),incident(2,"A","e1","X")]);
  ok(eq(show(common).slice(0,2),[D,D]),"no-bank is not market-local");

  // Independent oracle: six prior terminal decisions, six second assertions,
  // receipt-late or equal-scope timely, with or without an integrity issue.
  const labels=["ABSENT","UNKNOWN",N,"FAILED",I,V];
  const payload=k=>[["ABSENT"],["UNKNOWN"],[N,1,"n"],["FAILED",1,"failure"],
                    frame(1,I),frame(1)][k];
  const outcomes={};let badPromotions=0,traces=0;
  for(let i=0;i<6;i++)for(let j=0;j<6;j++)
    for(const delayed of [false,true])for(const issue of [false,true]){
      const firstSeal=seal(1,"A",payload(i)),r=[firstSeal];
      let n=1;
      if(delayed)r.push(late(++n,"A","e1","late-"+labels[j]));
      else if(i===j)r.push(firstSeal);
      else r.push(seal(++n,"A",payload(j)));
      if(issue)r.push(incident(++n,"A","e1","ALL"));
      const out=run(r,plan,n),x=out.ledger[0].markets[0];
      const expected=issue||(!delayed&&i!==j)?D:labels[i];
      ok(x[1]===labels[i]&&x[2]===expected,"transition oracle");
      if(i!==5&&x[2]===V)badPromotions++;
      outcomes[x[2]]=(outcomes[x[2]]||0)+1;
      r.push(late(++n,"A","e1","extra",26));
      ok(eq(run(r,plan,n).uses,out.uses),"late cannot rescore");
      traces++;
    }
  ok(traces===144&&badPromotions===0,"no terminal promotion");
  ok(outcomes[D]===102&&labels.every(k=>outcomes[k]===7),"closed form");
  return {mode:"synthetic",checks,traces,outcomes,badPromotions,
    original:count(full,"original"),current:count(full,"current"),atomic:count(run(rows,atomic),"current")};
}
if(typeof module!=="undefined")module.exports=testSchedule;
