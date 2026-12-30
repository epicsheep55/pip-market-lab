// Pure in-memory checks. Supply the two verified released JSON packets as objects.
// No file access, external requests, order functionality, or reconstruction of omitted receipts.
export function releaseAudit(p,f) {
 const ensure=(v,label)=>{if(!v)throw Error(label)};
 const sum=a=>a.reduce((x,y)=>x+y,0), mean=a=>a.length?sum(a)/a.length:null;
 const close=(x,y)=>x===null||y===null?x===y:Math.abs(x-y)<1e-9;
 const group=(rows,k)=>[0,1,2,3].map(i=>rows.filter(r=>r.slot===i).map(r=>r[k]));
 const summary=(rows,k)=>mean(group(rows,k).filter(a=>a.length).map(mean));
 const cash=p.records.filter(r=>r.comparison==='cash');
 const cashID=new Map(cash.map(r=>[r.slot+'-'+r.asset,r]));
 const choices=p.comparisons.map(c=>{
  const rows=p.records.filter(r=>r.comparison===c.comparison), valid=rows.filter(r=>r.status==='priced');
  ensure(c.selected===rows.length && c.paired===valid.length,c.comparison);
  for(const r of rows){
   const orig=cashID.get(r.slot+'-'+r.asset);
   for(const k of ['category','bid','ask','later_bid','volume','entry_gate','resale_gate','quote','minimum','yes'])ensure(orig[k]===r[k],k);
   if(r.status!=='priced'){ensure(r.gross===null&&r.net===null,'missing');continue;}
   ensure(close(r.net,.998*r.gross-(r.count?0:.2)),'fee');
   ensure(close(r.stress,.995*r.gross-(r.count?0:.5)),'stress');
   if(!r.count)ensure(close(r.gross,100*(r.later_bid/r.ask-1)),'gross');
  }
  for(const [k,v] of Object.entries({net:'net',gross:'before',stress:'stress'}))ensure(close(summary(valid,k),c[v]),c.comparison+'-'+k);
  for(const [a,v] of Object.entries(c.remove_asset))ensure(close(summary(valid.filter(r=>r.asset!==a),'net'),v),'deletion');
  const direct=valid.filter(r=>r.peers===r.asset);
  return {name:c.comparison,selected:rows.length,priced:valid.length,represented:c.starts,net:c.net,pooled:mean(valid.map(r=>r.net)),only_self:direct.length,nonself_slots:group(valid.filter(r=>r.asset!==r.peers),'net').filter(a=>a.length).length,net_excluding_sole_self:summary(valid.filter(r=>r.asset!==r.peers),'net')};
 });
 ensure(cashID.size===cash.length&&cash.length===14,'cash');
 ensure(f.sources.length===8&&new Set(f.sources).size===8&&f.sources.every((s,i)=>p.sources[i]===s),'digests');
 const teams=Object.values(f.by_team);
 for(const rows of [teams,Object.values(f.by_quote),f.by_slot,[f.voting,f.tracking]]) {
  ensure(sum(rows.map(x=>x.obs))===f.all.obs,'obs');
  for(const t of f.all.tiers)ensure(sum(rows.map(x=>x.tiers.find(y=>t.minimum===y.minimum)?.observations||0))===t.observations,'tier');
 }
 const a=f.by_quote.USDT,b=f.by_quote.USDC,both=a.assets+b.assets-f.all.assets;
 ensure(f.by_slot.every(x=>x.obs===x.assets&&x.assets===x.pairs),'slot uniqueness');
 const byTier=teams.map(x=>x.tiers.find(t=>t.minimum===1)?.observations||0);
 const lower=sum(teams.map((x,i)=>Math.ceil(byTier[i]/4))),upper=sum(teams.map((x,i)=>Math.min(x.pairs,byTier[i])));
 return {digests:{'public-04':'ed4709251a6c82f3f7564b22e850b6c03eab1bb1ec2b9ef7145dbfa018a5e725','floors-04':'a9261708308b969e487f4f422057219e69a797498590860edbd0c517f6b3b09b'},
 verified:'Rows and packet summaries only. Matching ordered digest lists do not prove receipt order, source identity, timing or venue.',
 rows:p.records.length,distinct_slot_asset:cashID.size,all_scores_checked:choices.length,
 cash_positive:cash.filter(r=>r.net>0).length,slots:group(cash,'net').map(a=>({n:a.length,mean:mean(a)})),
 all_cash_rows_blocked:cash.every(r=>r.entry_gate==='too_high'&&r.resale_gate==='too_high'),
 contrasts:choices,floors:{observations:f.all.obs,pairs:f.all.pairs,bases:f.all.assets,USDT_only:a.assets-both,USDC_only:b.assets-both,both,one_quote_unit_observations:sum(byTier),one_quote_unit_unique_pair_bounds_given_team_partition:[lower,upper],qualifying:f.all.qualifying_pairs}};
}

export function lockChecks() {
  // Initial and revised charges are synthetic. Money is in lamports or 1e-11 USD ticks.
  const B=754475n,T=767350n,L=B+T,F=50000n,usd=6129n,scale=100000n;
  const cap=820000n*scale,principal=723662n*scale;
  const check=(v,name)=>{if(!v)throw Error(name)};
  const money=t=>[String(t/100000000000n),String(t%100000000000n).padStart(11,'0')].join('.');
  const one=principal+(B+T+F)*usd, both=one+F*usd, shared=one+T*usd;
  check(one<=cap && cap<both && cap<shared,'timing');
  check((cap-(L+2n*F)*usd)/scale===720598n,'reserve');
  const funding=[0,0,0,0];
  let frozen=0,replayed=0,capped=0,over=0,under=0,equal=0;
  for(let path=0;path<256;path++) {
    const draws=Array.from({length:4},(_,i)=>(path>>(2*i))&3);
    const rowCharges=draws.filter(i=>i!==2).length;
    const active=new Set(draws.map(i=>'ABAC'[i])).size;
    frozen+=rowCharges;
    replayed+=active;
    capped+=Math.min(active,2);
    if(rowCharges>active)over++;else if(rowCharges<active)under++;else equal++;
    funding[active]++;
  }
  check(frozen===768&&replayed===590&&capped===494,'bootstrap');
  check(over===147&&under===21&&equal===88,'labels');
  const orders=[[-20,20,0],[-20,0,20],[20,-20,0],[20,0,-20],[0,-20,20],[0,20,-20]];
  function cycle(order,lockAt,markNative) {
    let cash=120,pending=0;
    for(let i=0;i<3;i++){
      let due=pending;
      if(markNative)due=due*(100+order[i])/100;
      pending=0;
      if(cash>=100){
        cash-=100;
        if(i===lockAt)pending=100+order[i];
        else cash+=100+order[i];
      }
      cash+=due;
    }
    return {cash,pending,wealth:cash+pending};
  }
  function regime(native,joint) {
    const paths=orders.flatMap(o=>(joint?[o.indexOf(-20)]:[0,1,2]).map(i=>cycle(o,i,native)));
    const m=k=>paths.reduce((a,r)=>a+r[k],0)/paths.length;
    return {paths:paths.length,meanCashCents:m('cash'),meanLockedCents:m('pending'),meanMarkedCents:m('wealth')};
  }
  const jf=regime(false,true), sf=regime(false,false), jn=regime(true,true),sn=regime(true,false);
  check(jf.meanCashCents===sf.meanCashCents && sf.meanMarkedCents===120,'funding path');
  check(Math.abs(jn.meanMarkedCents-(120-4/3))<1e-8,'native repricing');
  const outstanding=Array.from({length:3},(_,j)=>[0n,300000n].map(x=>Number(L*BigInt(j)+T-x))).flat().sort((a,b)=>a-b);
  return {scope:'Synthetic only. Frozen funding is not expense. The three-shock test uses cents.',
   USD:{one_fee_and_two_locks:money(one),both_fees_plus_locks:money(both),
     second_target_with_shared_bridge:money(shared),exact_target_reuse_incremental:money(principal+F*usd),
     second_asset_incremental:money(principal+(T+F)*usd),seven_targets_and_one_bridge:money((B+7n*T)*usd),
     repeated_full_23_total:money(L*23n*usd),principal_ceiling_two_fees_micro:String((cap-(L+F*2n)*usd)/scale)},
   outstanding_lamport_scenarios:outstanding,
   bootstrap_256:{frozen,replayed,capped,over,under,equal,distinctFrequency:funding},
   shockScenarios:{jointFixed:jf,shuffledFixed:sf,jointNative:jn,shuffledNative:sn}};
}
