/* Pure synthetic test. No imports, I/O, external data or live inputs.
   T is the public observation time in integer ms. Expiry is inclusive.
   Receipt order wins. Simultaneous packets require a trustworthy sequence.
   Within one packet, choose the earliest undisputed valid source stamp.
   A later valid correction to a selected stamp disputes it without replacement. */
(() => {
'use strict';
let checks=0;
function check(ok,label){ if(!ok)throw Error(label);checks++ }
const T=1800000000000, S=1000;
const stamp=x=>Number.isSafeInteger(x)&&x>=T-120*S&&x<T+48e6;
const row=(m,b,a,more={})=>({m,b,a,end:m+120*S,symbol:'AUSDT',team:1,...more});
const packet=(o,seq,...rows)=>({o,seq,rows});
const signature=q=>[q.m,q.b,q.a,q.end].join('|');
const book=(q,o)=>stamp(q.m)&&stamp(o)&&stamp(q.end)&&q.m<=o&&o<=Math.min(q.end,q.m+120*S)&&
  Number.isFinite(q.b)&&Number.isFinite(q.a)&&q.b>0&&q.a>q.b;
const ok=(q,o,u)=>book(q,o)&&u<=q.m&&q.m<=u+90*S&&o<=u+120*S;
// The fixture uses exact turnover strings of up to eight decimal places.
const vol=x=>typeof x==='string'&&/^[0-9]{1,20}(?:[.][0-9]{1,8})?$/.test(x)?
    BigInt(x.split('.')[0]+(x.split('.')[1]||'').padEnd(8,'0')):null;
const candidate=(t,extra={})=>row(t,99,100,{pass:true,yes:11,wait:0,central:true,veto:false,volume:'500000000.00000001',...extra});
const complete=(...rows)=>Array.from({length:9},(_,i)=>({team:i+1,rows:rows.filter(r=>r.team===i+1)}));
function pick(t,teams){
  if(!stamp(t)||teams.length!==9||new Set(teams.map(x=>x.team)).size!==9||
    teams.some(x=>!Number.isInteger(x.team)||x.team<1||x.team>9||!Array.isArray(x.rows)))return 'unavailable';
  const seen=new Map();
  for(const team of teams)for(const q of team.rows){
    if(q.pass!==true||!Number.isInteger(q.yes)||q.yes<10||q.yes>12||q.wait!==0||
      q.central!==true||q.veto!==false||!book(q,t))continue;
    if(q.team!==team.team||!q.symbol)return 'conflict';
    const old=seen.get(q.symbol);
    if(old&&(old.team!==q.team||old.yes!==q.yes||vol(old.volume)!==vol(q.volume)||
        signature(q)!==signature(old)))return 'conflict';
    seen.set(q.symbol,q);
  }
  if(!seen.size)return 'no_flag';
  const all=[...seen.values()],max=Math.max(...all.map(q=>q.yes)),tied=all.filter(q=>q.yes===max);
  if(tied.some(q=>!vol(q.volume)))return 'conflict';
  return tied.sort((x,y)=>vol(x.volume)===vol(y.volume)?(x.symbol<y.symbol?-1:1):vol(x.volume)>vol(y.volume)?-1:1)[0];
}
function first(lead,u,packets){
  const times=new Map(),bad=new Set();
  for(const p of packets){
    const rows=p.rows.filter(q=>q.team===lead.team&&q.symbol===lead.symbol&&ok(q,p.o,u));
    if(!rows.length)continue;
    if(!times.has(p.o))times.set(p.o,new Map());
    const unique=times.get(p.o),id=[...new Set(rows.map(signature))].sort().join(';');
    if(!unique.has(id)||unique.get(id).seq>p.seq)unique.set(id,{...p,rows});
  }
  let chosen=null;
  for(const time of [...times.keys()].sort((a,b)=>a-b)){
    const group=[...times.get(time).values()];
    if(!chosen&&group.length>1&&(group.some(p=>!Number.isSafeInteger(p.seq)||p.seq<0)||
      new Set(group.map(p=>p.seq)).size!==group.length))return 'disputed';
    for(const p of group.sort((a,b)=>a.seq-b.seq)){
      const m=new Map();
      for(const q of p.rows){
        if(chosen&&q.m===chosen.m&&signature(q)!==signature(chosen))return 'disputed';
        if(m.has(q.m)&&signature(m.get(q.m))!==signature(q))bad.add(q.m);
        m.set(q.m,q);
      }
      if(!chosen)chosen=[...m.values()].filter(q=>!bad.has(q.m)).sort((a,b)=>a.m-b.m)[0]||null;
    }
  }
  return chosen;
}
const ret=(ask,bid)=>100*(0.998*bid/ask-1);
function result(t,teams,packets){
  const lead=pick(t,teams);
  if(typeof lead==='string')return {status:lead};
  const delay=first(lead,t+60*S,packets),exit=first(lead,t+900*S,packets);
  if(delay==='disputed'||exit==='disputed')return {status:'disputed'};
  if(!exit)return {status:delay?'no_exit':'neither'};
  const original=ret(lead.a,exit.b);
  if(!delay)return {status:'no_delay',original};
  const delayed=ret(delay.a,exit.b);
  return {status:'paired',exit:exit.m,original,delayed,gap:delayed-original};
}
const a=candidate(T),teams=complete(a),b=candidate(T,{team:2,symbol:'BUSDT',volume:'500000000.00000002'});
const c=candidate(T,{team:3,symbol:'CUSDT',yes:10,volume:'900000000'});
check(pick(T,complete(a,b,c))===b,'exact turnover');
check(pick(T,complete(a,b,c).reverse())===b,'category order');
check(pick(T,complete(a,{...b,volume:a.volume},c))===a,'lexical');
check(pick(T,complete(a,{...b,volume:null}))==='conflict','missing key');
check(pick(T,complete(a,{...a,team:2}))==='conflict','team collision');
check(pick(T,complete(a,a))===a,'retransmit');
check(pick(T,complete(a,{...b,yes:12,veto:true}))===a,'veto');
check(pick(T,complete(a,{...b,yes:12,wait:1}))===a,'pending');
for(const s of [60,900]){
  const u=T+s*S;
  for(const [m,o,e,valid] of [[-1,1,99999,false],[0,120000,120000,true],[1,1,120001,true],
      [90000,120000,150000,true],[90001,120000,150000,false],[0,120001,125000,false],
      [80000,100001,100000,false],[80000,79999,100000,false]])
    check(ok(row(u+m,99,100,{end:u+e}),u+o,u)===valid,'time boundary');
  for(const m of [true,1800000000,Number.MAX_SAFE_INTEGER+1,u+0.1,NaN,null])
    check(!ok(row(m,99,100),u,u),'timestamp type');
}
const at=(s,bid,ask,more)=>row(T+s*S,bid,ask,more);
const seen=(s,seq,...rows)=>packet(T+s*S,seq,...rows);
const delay=seen(75,1,at(70,100,101));
const x=seen(930,1,at(920,103,104)),y=seen(995,2,at(910,98,99));
const selected=result(T,teams,[y,x,delay]),earlier=[x,y].sort((u,v)=>u.rows[0].m-v.rows[0].m)[0];
const alternative=result(T,teams,[delay,earlier]);
check(selected.exit===T+920*S&&selected.original>0&&selected.delayed>0,'first observed');
check(alternative.original<0&&alternative.delayed<0,'earlier stamp sign');
check(Math.abs(selected.original-2.794)<1e-10&&Math.abs(selected.delayed-1.77623762376)<1e-9,'single deduction');
check(ret(99.8,100)===0,'zero return');
check(result(T,complete(a,b),[delay,x]).status==='neither','no repick');
const ad=ps=>first(a,T+60*S,ps);
const mixed=[at(70,98,100),at(70,99,100),at(80,101,102),at(80,101,102)];
check(ad([seen(90,1,...mixed)]).a===102,'conflict and retry');
check(ad([seen(90,1,...mixed.reverse())]).a===102,'row order');
check(ad([seen(90,1,...mixed),seen(110,2,at(80,99,103)),seen(120,3,at(115,98,100))])==='disputed','no substitution');
const p=seen(90,2,at(70,99,100)),q=seen(90,1,at(75,104,105));
for(const duo of [[p,q],[q,p]]){
  check(ad(duo).a===105,'sequence');
  check(ad(duo.map(z=>({...z,seq:null})))==='disputed','ambiguous simultaneous packets');
}
const wrong=[at(61,89,90,{symbol:'AUSDC'}),at(62,90,91,{team:3})];
check(ad([seen(64,1,...wrong)])===null,'wrong identity');
check(ad([seen(64,1,...wrong,at(63,99,100))]).a===100,'matching team and pair');
check(ad([seen(80,1,at(55,99,100),at(65,99,0),at(68,101,101),at(69,102,101),
  at(70,99,100),at(75,97,98))]).a===100,'malformed before valid');
check(result(T,teams,[seen(150,1,at(150,99,100)),seen(1020,2,at(990,101,102))]).gap===0,'common bid');
check(result(T,teams,[delay,seen(1000,1,at(991,101,102))]).status==='no_exit','no reanchoring');
check(ok(at(1100,101,102),T+1204*S,T+1085*S),'shift to actual receipt');
check(!ok(at(1100,101,102),T+1204*S,T+900*S),'not nominal');
const slots=new Map();
function save(id,t,out){
 if(slots.has(id)){
   const old=slots.get(id);
   if(old.t!==t||JSON.stringify(old.out)!==JSON.stringify(out))old.conflict=true;
   return;
 }
 slots.set(id,{t,out});
}
for(let i=0;i<36;i++){
 const t=T+i*1200*S,lead=candidate(t);
 const start=i<2?[]:i<5?complete():i===5?complete(lead,{...lead,team:2}):complete(lead);
 const ps=[], z=i===14||i===15?100:101;
 if(!(i>=7&&i<=10)&&i!==13)ps.push(packet(t+70*S,1,row(t+70*S,z-1,z)));
 if(i===6)ps.push(packet(t+80*S,2,row(t+70*S,99,104)));
 if(i<11||i>=14)ps.push(packet(t+920*S,3,row(t+910*S,103,104)));
 save(i,t,result(t,start,ps));
}
const totals={};let originals=0,ties=0;
for(const {out} of slots.values()){
 totals[out.status]=(totals[out.status]||0)+1;
 if(Number.isFinite(out.original))originals++;
 if(out.gap===0)ties++;
}
check(slots.size===36&&totals.unavailable===2&&totals.no_flag===3&&totals.conflict===1&&
 totals.disputed===1&&totals.no_delay===4&&totals.no_exit===2&&totals.neither===1&&
 totals.paired===22&&ties===2&&originals===26,'slot conservation');
const saved=slots.get(20);save(20,saved.t,saved.out);
check(!saved.conflict&&slots.size===36,'slot retry');
save(20,saved.t+1,saved.out);
check(saved.conflict&&slots.size===36,'slot collision');
return {checks,selected,alternative,totals,ties,originals};
})()

