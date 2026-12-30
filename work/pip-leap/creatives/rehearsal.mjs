function rehearsal(){
  'use strict';
  const sequence=(n,from=0)=>Array.from({length:n},(_,i)=>i+from);
  const sum=x=>x.reduce((a,b)=>a+b,0),mean=x=>x.length?sum(x)/x.length:null;
  const assert=(test,msg)=>{if(!test)throw Error(msg)};
  const invalid=[16,33,34,55],empty=[12,29,48],missing=[14,27,38,54];
  const flags={};
  for(let i=7;i<=60;i++){
    if(invalid.includes(i)){flags[i]=null;continue;}
    flags[i]=[];
    if(empty.includes(i))continue;
    for(let j=0;j<9;j++){
      if((i+2*j)%7===0)continue;
      const r=Math.floor(i/(2+j%3))%3;
      const base=j+'-'+r, quote=(i+j)%5===0?'USDC':'USDT';
      const g=missing.includes(i)&&!flags[i].length?null:(37*i+29*j+13*r+11*i*j)%211-105;
      const net=g===null?null:998*g-20000;
      flags[i].push({j,base,quote,g,net});
    }
  }
  const decisions=[],rows=[];
  for(let i=9;i<=60;i++){
    const d={i,status:null};decisions.push(d);
    if(!flags[i]){d.status='invalid';continue;}
    if(!flags[i-1]||!flags[i-2]){d.status='unknownHistory';continue;}
    if(!flags[i].length){d.status='empty';continue;}
    const picks=flags[i].map(p=>{
      const matches=[1,2].filter(h=>flags[i-h].some(u=>u.base===p.base));
      const switches=matches.filter(h=>flags[i-h].some(u=>u.base===p.base&&u.quote!==p.quote));
      return {...p,repeat:matches.length!==0,lag:matches[0]??null,
        switchLatest:switches.length>0&&switches[0]===matches[0],
        switchAny:switches.length>0,exactLost:switches.length>0&&switches.length===matches.length};
    });
    const K=picks.length,rep=picks.filter(p=>p.repeat),R=rep.length;
    Object.assign(d,{K,R,mask:sequence(9).map(j=>{const p=picks.find(x=>x.j===j);return !p?'.':p.repeat?'R':'F'}).join('')});
    if(picks.some(p=>p.net===null)){
      d.status='missingBid';
      d.missingRepeat=picks.find(p=>p.net===null).repeat;
      continue;
    }
    d.status='complete';
    const G=sum(picks.map(p=>p.g)),GR=sum(rep.map(p=>p.g));
    const all=sum(picks.map(p=>p.net))/(100000*K);
    const delta=-sum(rep.map(p=>p.net))/(100000*K),uniform=-all*R/K;
    const gross=-GR/(100*K),excess=delta-uniform;
    const fresh=picks.filter(p=>!p.repeat);
    const contrast=R&&R<K?(mean(fresh.map(p=>p.net))-mean(rep.map(p=>p.net)))/100000:null;
    assert(Math.abs(excess-.00998*(R*G-K*GR)/(K*K))<1e-12,'fee cancellation');
    assert(Math.abs(excess-(contrast??0)*R*(K-R)/(K*K))<1e-12,'matched conditioning');
    assert(Math.abs(delta-(.998*gross+.2*R/K))<1e-12,'friction separation');
    rows.push({...d,picks,G,GR,all,delta,skip:all+delta,uniform,excess,contrast,gross});
  }
  function report(subset){
    if(!subset.length)return null;
    const allPicks=subset.flatMap(r=>r.picks);
    const rep=allPicks.filter(p=>p.repeat),mixed=subset.filter(r=>r.contrast!==null);
    const byName=Array.from(new Set(rep.map(p=>p.base))).sort();
    const avg=k=>mean(subset.map(d=>d[k]));
    const tally=k=>subset.filter(k).length;
    const sr=key=>rep.filter(p=>p[key]).length;
    const norm=(d,key)=>-sum(d.picks.filter(p=>p.repeat&&!p[key]).map(p=>p.net))/(100000*d.K);
    const worst=subset.reduce((a,b)=>a.delta>=b.delta?a:b);
    const omit=subset.filter(r=>r!==worst);
    const muted=byName.map(k=>{
      const diff=subset.map(d=>-sum(d.picks.filter(p=>p.repeat&&p.base!==k).map(p=>p.net))/(d.K*100000));
      return [k,mean(diff)];
    });
    return {n:subset.length,K7:tally(d=>d.K===7),slots:allPicks.length,
      distinct:new Set(allPicks.map(p=>p.base)).size, USDC:allPicks.filter(p=>p.quote==='USDC').length,
      repeated:rep.length,distinctRepeated:byName.length,
      avoidedLosses:rep.filter(p=>p.net<0).length,missedGains:rep.filter(p=>p.net>0).length,
      switchedLatest:sr('switchLatest'),switchedEither:sr('switchAny'),missedByQuoteKey:sr('exactLost'),
      onlyTwoBack:rep.filter(p=>p.lag===2).length,
      wins:tally(d=>d.delta>0),ties:tally(d=>d.delta===0),losses:tally(d=>d.delta<0),
      positiveAll:tally(d=>d.all>0),positiveSkip:tally(d=>d.skip>1e-12),
      improvedButLostToUniform:tally(d=>d.delta>0&&d.excess< -1e-12),
      improvedButLostToCash:tally(d=>d.delta>0&&d.skip< -1e-12),
      original:avg('all'),skip:avg('skip'),delta:avg('delta'),grossDelta:avg('gross'),
      fixedAvoided:mean(subset.map(d=>.2*d.R/d.K)),uniformDelta:avg('uniform'),
      uniformLevel:avg('all')+avg('uniform'),excess:avg('excess'),
      mixedOnly:mixed.length,freshMinusRepeat:mean(mixed.map(d=>d.contrast)),
      exactQuoteMistakeDelta:mean(subset.map(d=>norm(d,'exactLost'))),
      mostFavorable:worst.i,deltaAfterRemoving:mean(omit.map(d=>d.delta)),
      residualAfterRemoving:mean(omit.map(d=>d.excess)),
      muted:Object.fromEntries(muted)};
  }
  const primary=report(rows);
  const halves=[report(rows.filter(r=>r.i<=34)),report(rows.filter(r=>r.i>=35))];
  assert(rows.length===35&&primary.slots===272&&primary.K7===8,'coverage');
  assert(halves[0].slots===132&&halves[1].slots===140,'half coverage');
  // Integer-seeded MT19937 and category-order pool sampling, matching Python's Random.sample for n <= 8.
  function mt(seed){
    const state=new Uint32Array(624);
    state[0]=19650218;
    const mix=(v,k)=>Math.imul(v^(v>>>30),k);
    for(let i=1;i<624;i++)state[i]=mix(state[i-1],1812433253)+i;
    let i=1;
    for(const pass of [1,2]){
      for(let j=0;j<(pass===1?624:623);j++){
        state[i]=(state[i]^mix(state[i-1],pass===1?1664525:1566083941))+(pass===1?seed:-i);
        if(++i===624){state[0]=state[623];i=1;}
      }
    }
    state[0]=0x80000000;
    let ptr=624;
    return ()=>{
      if(ptr===624){
        for(let j=0;j<624;j++){
          const x=(state[j]&0x80000000)|(state[(j+1)%624]&0x7fffffff);
          state[j]=state[(j+397)%624]^(x>>>1)^((x&1)?0x9908b0df:0);
        }
        ptr=0;
      }
      let y=state[ptr++];
      y^=y>>>11;
      y^=(y<<7)&0x9d2c5680;
      y^=(y<<15)&0xefc60000;
      return (y^(y>>>18))>>>0;
    };
  }
  assert(mt(42)()===2746317213,'Python seed compatibility');
  const gen=mt(17281);
  function below(n){
    let v;
    do{v=gen()>>>Math.clz32(n)}while(v>=n);
    return v;
  }
  const draws=10000;
  let above=0,equal=0,total=0,sumSquares=0;
  const first=[];
  for(let j=0;j<draws;j++){
    let weighted=0;
    for(const r of rows){
      const pool=r.picks.slice();
      let net=0;
      for(let h=0;h<r.R;h++){
        const k=below(r.K-h);
        net+=pool[k].net;
        pool[k]=pool[r.K-h-1];
      }
      weighted-=net*(56/r.K);
    }
    const x=weighted/(56*100000*rows.length);
    if(j<4)first.push(x);
    total+=x;
    sumSquares+=x*x;
    if(Math.abs(x-primary.delta)<=1e-12)equal++;
    else if(x>primary.delta)above++;
  }
  const variance=sum(rows.map(r=>{
    const v=mean(r.picks.map(p=>(p.g-r.G/r.K)**2));
    return .00998**2*v*r.R*(r.K-r.R)/(r.K*r.K*(r.K-1)*rows.length**2);
  }));
  const statusCounts=Object.fromEntries(['invalid','unknownHistory','empty','missingBid','complete'].map(k=>
    [k,decisions.filter(d=>d.status===k).length]));
  const simulation={varianceExact:variance,sdExact:Math.sqrt(variance),draws,seed:17281,first,above,equal,atLeast:(above+equal)/draws,
    mean:total/draws,sd:Math.sqrt(sumSquares/draws-(total/draws)**2)};
  return {unit:'net percentage points, integer net field in hundred-thousandths of a point',primary,halves,simulation,statusCounts,decisions,rows};
}
console.log(JSON.stringify(rehearsal(),null,2));
