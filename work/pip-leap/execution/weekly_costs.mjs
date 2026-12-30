export function weeklyCosts(packet) {
  // Caller verifies SHA-256 7f3c6a94fac54e8e33c4355a726708e8255200422bcc0787d47e0bc3c522a423.
  const check = (ok, msg) => { if (!ok) throw Error(msg); };
  check(packet.design === '28c4ae4feeef9f47c58a5ed0b05345bf13b6dacdd467ffe545532d7c62d762bd','protocol');
  check(packet.dates.length === 78 && packet.dates.every((t,i) =>
    Date.parse(t) === Date.UTC(2025,1,1) + i * 604800000), 'calendar');
  const P = 723662, F = 6129;
  const profiles = {raw:[1,1,0], once:[499,500,0], twice:[249001,250000,0],
    primary:[249001,250000,F], stress:[39601,40000,F]};
  const sum = (a, f) => a.reduce((s,x) => s+f(x), 0);
  function price(v) {
    if (v == null) return null;
    check(/^\d+\.\d{8}$/.test(v),'precision');
    const p = BigInt(v.replace('.',''));
    check(p>0n,'nonpositive price');
    return p;
  }
  function gain(t, profile, principal=P) {
    const [num,den,f] = profiles[profile];
    return Number(BigInt(principal)*t.exit*BigInt(num)/(t.entry*BigInt(den))) - principal - f;
  }
  function choose(n,k) {
    let c=1n;
    for (let i=1;i<=k;i++) c=c*BigInt(n-i+1)/BigInt(i);
    return c;
  }
  function calendar(names, raw) {
    const priceAt = (n,i,k) => price(raw[n][i][k]);
    const rank = (a,b) => {
      const z=a.close*b.open-b.close*a.open;
      if (z === 0n) return a.name < b.name ? -1 : a.name > b.name ? 1 : 0;
      return z > 0n ? -1 : 1;
    };
    const winners=[], rows=[], rejected={decision:[], history:[], prices:[]};
    for (let i=1;i<=76;i++) {
      const scores=names.map(name=>({name,open:priceAt(name,i-1,'open0'),close:priceAt(name,i,'before')}));
      if (scores.every(t=>t.open && t.close))
        winners[i]=[scores.slice(0,3),scores.slice(3)].map(g=>g.sort(rank)[0].name);
      if (i<3) continue;
      if (!winners[i]) { rejected.decision.push(i); continue; }
      if (!winners[i-1] || !winners[i-2]) { rejected.history.push(i); continue; }
      const legs=winners[i].map((name,side)=>({
        name,entry:priceAt(name,i,'open1'),exit:priceAt(name,i+1,'open1'),
        repeat:[1,2].some(lag=>winners[i-lag][side]===name)
      }));
      if (legs.some(t=>!t.entry || !t.exit)) { rejected.prices.push(i); continue; }
      rows.push({i,legs,pair:winners[i].join('/'),half:i<=39 ? 1:2,skips:legs.filter(t=>t.repeat).length});
    }
    const hold=names.map(name=>({name,entry:priceAt(name,3,'open1'),exit:priceAt(name,77,'open1')}));
    return {rows,rejected,hold};
  }
  function match(rows, profile, key) {
    const cells={};
    for (const row of rows) {
      if (row.skips!==1) continue;
      const [a,b]=row.legs;
      const D=gain(a,profile)-gain(b,profile), I=Number(a.repeat);
      const c=cells[key(row)] ??= {n:0,k:0,S:0,T:0,Q:0};
      c.n++;
      c.k+=I;
      c.S+=D;
      c.T+=I*D;
      c.Q+=D*D;
    }
    let delta=0,variance=0,schedules=1n,overlap=0,dates=0;
    for (const [label,{n,k,S,T,Q}] of Object.entries(cells)) {
      const uniform=label==='uniform';
      delta+=(uniform ? .5 : k/n)*S-T;
      schedules*=uniform ? 2n**BigInt(n) : choose(n,k);
      if (uniform) variance+=Q/4;
      if (k && k<n) {
        overlap++;
        dates+=n;
        if (!uniform) variance+=k*(n-k)/(n-1)*(Q/n-(S/n)**2);
      }
    }
    const c=100/(2*P*rows.length);
    return {excessPP:delta*c, sdPP:Math.sqrt(variance)*c, variancePP:variance*c*c,
            schedules:String(schedules),overlap,dates,cells};
  }
  const keys={uniform:()=>'uniform',pooled:()=>'all',pair:r=>r.pair,pairHalf:r=>r.pair+'-'+r.half};
  function analyze(rows) {
    const all=rows.flatMap(r=>r.legs), skipped=all.filter(t=>t.repeat), kept=all.filter(t=>!t.repeat);
    const stats={};
    for (const [name,[n,d,f]] of Object.entries(profiles)) {
      const full=sum(all,t=>gain(t,name)), retained=sum(kept,t=>gain(t,name));
      const change=retained-full;
      check(change===-sum(skipped,t=>gain(t,name)),'omission identity');
      const floorLoss=sum(skipped,t=>{
        const den=t.entry*BigInt(d);
        return Number((BigInt(P*n)*t.exit)%den)/Number(den);
      });
      const c=100/(all.length*P);
      const matches=Object.fromEntries(Object.entries(keys).map(([k,fn])=>[k,match(rows,name,fn)]));
      stats[name]={full,retained,change,floorLoss,fullPct:full*c,retainedPct:retained*c,
        changePP:change*c,matches,positive:all.filter(t=>gain(t,name)>0).length};
    }
    const {raw,once,twice,primary}=stats;
    const bridge=[raw.change,once.change-raw.change,twice.change-once.change,skipped.length*F];
    check(primary.change===sum(bridge,t=>t),'fixed fees');
    for (const label of Object.keys(keys))
      check(primary.matches[label].excessPP===twice.matches[label].excessPP,'fixed charge cancellation');
    const physical=[all,skipped,kept].map(arr=>{
      const odd=arr.filter(t=>(gain(t,'primary')+P+F)%2).length;
      const result=sum(arr,t=>gain(t,'primary',P/2));
      check(2*result===sum(arr,t=>gain(t,'primary'))-arr.length*F-odd,'half-ticket rounding');
      return {count:arr.length,odd,result};
    });
    return {N:rows.length,mask:[0,1,2].map(j=>rows.filter(r=>r.skips===j).length),
      total:all.length, skipped:skipped.length, kept:kept.length, stats,bridge,physical};
  }
  const output={};
  for (const [panel,raw] of Object.entries(packet.raw)) {
    const names=Object.keys(raw).sort();
    const {rows,rejected,hold}=calendar(names,raw);
    check(rows.length && rows.length+Object.values(rejected).flat().length===74,'coverage');
    const result=analyze(rows);
    const all=rows.flatMap(r=>r.legs);
    const tickets=all.filter(t=>t.repeat);
    const changes=rows.map(r=>({i:r.i,change:-sum(r.legs,t=>t.repeat?gain(t,'primary'):0)}));
    const best=changes.reduce((x,y)=>x.change>=y.change?x:y);
    const minusBest=analyze(rows.filter(r=>r.i!==best.i));
    const mute=Object.fromEntries(names.map(name=>[name,-sum(tickets.filter(t=>t.name!==name),t=>gain(t,'primary'))]));
    const coverage=names.map(name=>[name,all.filter(t=>t.name===name).length,
      all.filter(t=>t.name===name&&!t.repeat).length]);
    const carryLinks=sum(rows,r=>r.legs.filter(t=>rows.some(s=>s.i===r.i-1 && s.legs.some(q=>q.name===t.name))).length);
    const buyHold={rawGrossPct:100*sum(hold,t=>Number(t.exit)/Number(t.entry)-1)/6,
      rawFlooredPct:100*sum(hold,t=>gain(t,'raw'))/(6*P),netPct:100*sum(hold,t=>gain(t,'primary'))/(6*P)};
    // Conditional illustration only. Missing price windows consume no slots in this sensitivity.
    const slotStress = [1,2,3,4].map(span=>{
      const accepts=[];
      let omissions=0,peak=0;
      for (const r of rows) {
        const used=sum(accepts.filter(s=>r.i-s.i<span),t=>t.n);
        const want=2-r.skips;
        const n=Math.min(3-used,want);
        accepts.push({i:r.i,n});
        omissions+=want-n;
        peak=Math.max(peak,sum(rows.filter(s=>s.i<=r.i && r.i-s.i<span),t=>2-t.skips));
      }
      return {span,peak,omissions};
    });
    const halves=[1,2].map(h=>analyze(rows.filter(r=>r.half===h)));
    const prePost = (set,x)=>sum(set,t=>gain(t,'primary',P-x)-2*x);
    if(panel==='mixed'){
      check(prePost(all,3958)===61 && prePost(all,3959)===-243,'both sides');
      check(prePost(tickets,8226)===151 && prePost(tickets,8227)===-41,'skipped charges');
    }
    check(result.stats.primary.change===(panel==='mixed'?-1554337:1498612),'ticket total');
    check(result.stats.primary.matches.pairHalf.schedules===(panel==='mixed'?'15552':'1440'),'strata');
    output[panel]={...result,rejected,halves,best,minusBest,mute,coverage,carryLinks,buyHold,slotStress};
  }
  return output;
}
