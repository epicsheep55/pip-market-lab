// Local, fixed retrospective packet. Print the complete report without writing any source.
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
function checked(filename, digest) {
  const data=readFileSync(new URL('../director/'+filename,import.meta.url));
  if(createHash('sha256').update(data).digest('hex')!==digest)throw Error('Unexpected input '+filename);
  return data;
}
const design='28c4ae4feeef9f47c58a5ed0b05345bf13b6dacdd467ffe545532d7c62d762bd';
checked('Weekly-design.md',design);
const packet=JSON.parse(checked('weekly-observations.json','7f3c6a94fac54e8e33c4355a726708e8255200422bcc0787d47e0bc3c522a423').toString('utf8'));
if(packet.design!==design)throw Error('Wrong design');
function weeklyStudy(packet) {
  "use strict";
  const principal=723662, modes={
    raw:[1000000,0],once:[998000,0],primary:[996004,6129],stress:[990025,6129]
  };
  const groups={mixed:[['BNB','BTC','ETH'],['TAO','XRP','ZEC']],ecosystem:[['BONK','JUP','ORCA'],['PYTH','RAY','WIF']]};
  const check=(b,reason)=>{if(!b)throw Error(reason);};
  const sum=xs=>xs.reduce((s,x)=>s+x,0);
  const avg=xs=>xs.length?sum(xs)/xs.length:null;
  const tally=xs=>{const t={};for(const x of xs)t[x]=(t[x]??0)+1;return t};
  const near=(x,y,tol=1e-7)=>Math.abs(x-y)<tol;
  const order=o=>JSON.stringify(Object.entries(o).sort((a,b)=>a[0].localeCompare(b[0])));
  function choose(n,k){
    let c=1n;
    for(let i=1;i<=k;i++)c=c*BigInt(n-i+1)/BigInt(i);
    return c;
  }
  function parse(p){
    if(p==null)return null;
    check(/^\d+(?:\.\d{1,8})?$/.test(p),'malformed price');
    const [base,dec='']=p.split('.');
    const q=BigInt(base+dec.padEnd(8,'0'));
    check(q>0n,'nonpositive price');
    return q;
  }
  function gain(e,x,mode){
    const [ppm,fee]=modes[mode];
    check(e>0n&&x>0n,'unpriced');
    const net=Number(BigInt(principal)*BigInt(ppm)*x/(1000000n*e))-principal-fee;
    check(Number.isSafeInteger(net),'gain precision');
    return net;
  }
  function norm(data,keys){
    return Object.fromEntries(keys.map(k=>[k,data[k].map(row=>Object.fromEntries(
      Object.entries(row).map(([key,value])=>[key,parse(value)])))]));
  }
  const half=i=>i<=39?1:2;
  function ranks(data,teams){
    const out=Array(77).fill(null);
    for(let i=1;i<=76;i++){
      if(teams.flat().some(a=>!data[a][i].before||!data[a][i-1].open0))continue;
      out[i]=teams.map(team=>team.reduce((u,v)=>{
        const z=data[u][i].before*data[v][i-1].open0-data[v][i].before*data[u][i-1].open0;
        return z>0n||z===0n&&u<v?u:v;
      }));
    }
    return out;
  }

  function book(data,teams){
    const leaders=ranks(data,teams), decisions=[], statuses=[], valid=[];
    for(let i=1;i<=76;i++){
      if(!leaders[i])decisions.push(i);
      if(i<3)continue;
      const labels=leaders[i], record={i,half:half(i),leaders:labels,status:'complete'};
      if(!labels)record.status='missing_rank';
      else if(!leaders[i-1]||!leaders[i-2])record.status='missing_history';
      else{
        record.rep=labels.map((a,j)=>Number(leaders[i-1][j]===a||leaders[i-2][j]===a));
        record.r=sum(record.rep);
        const prices=labels.map(a=>[data[a][i].open1,data[a][i+1].open1]);
        if(prices.some(pair=>pair.some(x=>!x)))record.status='missing_price';
        else{
          const net={};
          for(const m of Object.keys(modes))net[m]=prices.map(([e,x])=>gain(e,x,m));
          net.exactRaw=prices.map(([e,x])=>principal*(Number(x)/Number(e)-1));
          valid.push({...record,net});
        }
      }
      statuses.push(record);
    }
    check(statuses.length===74,'scheduled count');
    return {leaders,decisions,statuses,valid};
  }
  function strata(items,mode){
    const cells=new Map();
    for(const d of items)if(d.r===1){
      const name=mode==='global'?'all':d.leaders.join('/')+(mode==='pairHalf'?'#'+d.half:'');
      if(!cells.has(name))cells.set(name,[]);
      cells.get(name).push(d);
    }
    return cells;
  }
  function condition(rows,mode,details=false){
    const V=rows.length;
    if(!V)return null;
    const cells=strata(rows,mode);
    let variance=0, composition=0, residual=0, uniform=0, overlap=0, opposite=0, shifted=0, assignments=1n;
    const diagnostics={};
    for(const [key,entries] of cells){
      const n=entries.length,k=sum(entries.map(d=>d.rep[0])),p=k/n;
      const ds=entries.map(d=>d.y[0]-d.y[1]);
      const mean=avg(ds), popVar=avg(ds.map(q=>(q-mean)**2));
      const varHere=n===1?0:k*(n-k)/(n-1)*popVar/(4*V*V);
      const c=-(p-.5)*sum(ds)/(2*V);
      const t=-sum(ds.map((d,i)=>(entries[i].rep[0]-p)*d))/(2*V);
      const a=choose(n,k);
      variance+=varHere;
      composition+=c;
      residual+=t;
      uniform-=sum(ds.map((d,i)=>(entries[i].rep[0]-.5)*d))/(2*V);
      assignments*=a;
      if(k>0&&k<n){overlap++;opposite+=n;shifted+=2*Math.min(k,n-k);}
      if(details)diagnostics[key]={n,k,schedules:String(a),meanAminusB:mean,composition:c,residual:t,variance:varHere};
    }
    check(near(uniform,composition+residual),'decomposition');
    const result={groups:cells.size,overlapGroups:overlap,overlapRows:opposite,matchedRows:shifted,
      assignments:String(assignments),composition,residual,variance,sd:Math.sqrt(variance)};
    if(details)result.strata=diagnostics;
    return result;
  }

  function summary(items,mode,detail=false){
    if(!items.length)return null;
    const rows=items.map(d=>{
      const y=d.net[mode],all=sum(y)/2;
      const delta=-sum(y.map((v,j)=>v*d.rep[j]))/2;
      const expected=-all*d.r/2;
      return {...d,y,all,delta,expected,excess:delta-expected};
    });
    const best=rows.reduce((a,b)=>a.delta>=b.delta?a:b);
    const stats={
      valid:rows.length,repeatCount:tally(rows.map(d=>d.r)),
      original:avg(rows.map(d=>d.all)),skip:avg(rows.map(d=>d.all+d.delta)),
      delta:avg(rows.map(d=>d.delta)),expected:avg(rows.map(d=>d.expected)),
      excess:avg(rows.map(d=>d.excess)),
      grossExcess:avg(rows.map(d=>{const g=d.net.exactRaw;return d.r===1?(g[1-d.rep.indexOf(1)]-g[d.rep.indexOf(1)])/4:0;})),
      freshMinusRepeat:avg(rows.filter(d=>d.r===1).map(d=>d.excess*4)),
      excludedBest:best.i,omitBest:avg(rows.filter(d=>d!==best).map(d=>d.delta)),
      omitBestExcess:avg(rows.filter(d=>d!==best).map(d=>d.excess)),
      omitBestPairHalfResidual:condition(rows.filter(d=>d!==best),'pairHalf')?.residual??null,
      mute:{}
    };
    for(const key of Array.from(new Set(rows.flatMap(d=>d.leaders))).sort()){
      stats.mute[key]=avg(rows.map(d=>-sum(d.y.map((g,j)=>d.leaders[j]===key?0:g*d.rep[j]))/2));
    }
    for(const control of ['global','pair','pairHalf']){
      stats[control]=condition(rows,control,detail);
      check(near(stats.excess,stats[control].residual+stats[control].composition),'weight mismatch');
    }
    check(near(stats.delta,stats.skip-stats.original),'income');
    check(near(stats.delta,stats.expected+stats.excess),'control');
    return stats;
  }
  function overview(entries,detail=false){
    const out={};
    for(const mode of [...Object.keys(modes),'exactRaw'])out[mode]=summary(entries,mode,detail&&mode==='primary');
    for(const h of [1,2])out['half'+h]=summary(entries.filter(r=>r.half===h),'primary');
    const p=out.primary;
    p.grossChange=out.exactRaw.delta;
    p.costAvoided=p.delta-p.grossChange;
    p.fixedAvoided=6129*avg(entries.map(d=>d.r))/2;
    p.frictionAndRounding=p.costAvoided-p.fixedAvoided;
    p.minGrossPct=Math.min(...entries.flatMap(d=>d.net.exactRaw))*100/principal;
    p.maxGrossPct=Math.max(...entries.flatMap(d=>d.net.exactRaw))*100/principal;
    return out;
  }
  function exposure(data,teams){
    const byAsset={};
    for(const a of teams.flat()){
      const e=data[a][3].open1,x=data[a][77].open1;
      if(!e||!x)return null;
      byAsset[a]={grossPct:(Number(x)/Number(e)-1)*100,
        floorRaw:gain(e,x,'raw'),primary:gain(e,x,'primary')};
    }
    const values=Object.values(byAsset);
    return {byAsset,grossPct:avg(values.map(x=>x.grossPct)),primaryPct:avg(values.map(x=>x.primary))*100/principal};
  }

  function simulate(data,teams,history,c,t){
    const moves=Array(77).fill(0);
    for(const entries of strata(history.valid,'pairHalf').values()){
      const aa=entries.filter(d=>d.rep[0]), bb=entries.filter(d=>d.rep[1]);
      for(const d of entries)moves[d.i]=2*c*Math.sign(aa.length-bb.length);
      for(let j=0;j<Math.min(aa.length,bb.length);j++){
        moves[aa[j].i]-=t;
        moves[bb[j].i]+=t;
      }
    }
    const synthetic={};
    const mask=(row,p)=>Object.fromEntries(Object.entries(row).map(([key,x])=>[key,x===null?null:p]));
    for(let j=0;j<2;j++)for(const a of teams[j]){
      let p=100n*(200n**77n);
      synthetic[a]=[mask(data[a][0],p)];
      for(let i=0;i<=76;i++){
        const adj=history.leaders[i]?.[j]===a?0:history.leaders[i+1]?.[j]===a?1:-1;
        const factor=200+(j===0?2:-2)*moves[i]+adj;
        check(p%200n===0n&&factor>=193&&factor<=207,'price domain');
        p=p*BigInt(factor)/200n;
        synthetic[a].push(mask(data[a][i+1],p));
      }
    }
    const rebuilt=book(synthetic,teams);
    for(const k of ['leaders','decisions','statuses']){
      check(JSON.stringify(rebuilt[k])===JSON.stringify(history[k]),'masked '+k);
    }
    const pairs=[],names=[];
    for(const d of rebuilt.valid){
      for(let j=0;j<2;j++){
        const m=(j===0?1:-1)*moves[d.i];
        check(near(m,100*d.net.exactRaw[j]/principal),'winner gross');
        pairs.push([d.half,...d.leaders,d.r,j,m].join('/'));
        names.push([d.leaders[j],m].join('/'));
      }
    }
    return {moves,stats:overview(rebuilt.valid,true),pairCounts:order(tally(pairs)),assetCounts:order(tally(names))};
  }

  const res={units:'micro USDT per original start except percentages and counts',panels:{}};
  for(const [key,teams] of Object.entries(groups)){
    const data=norm(packet.raw[key],teams.flat());
    const history=book(data,teams);
    const real=overview(history.valid,true);
    const worlds={};
    for(const [c,t] of [[1,1],[1,-1],[-1,1],[-1,-1],[0,0],[1,0],[0,1]]){
      const s=simulate(data,teams,history,c,t);
      if(t<0){
        const other=worlds[[c,-t]];
        check(s.pairCounts===other.pairCounts&&s.assetCounts===other.assetCounts,'marginal gross');
        for(const mode of [...Object.keys(modes),'exactRaw']){
          const u=s.stats[mode].pairHalf,v=other.stats[mode].pairHalf;
          check(near(u.composition,v.composition),'counterfactual composition');
          check(Math.sign(u.residual)===-Math.sign(v.residual),'timing sign');
        }
      }
      worlds[[c,t]]=s;
    }
    for(const s of Object.values(worlds)){delete s.pairCounts;delete s.assetCounts;}
    res.panels[key]={statuses:tally(history.statuses.map(d=>d.status)),badDecision:history.decisions,
      missing:history.statuses.filter(d=>d.status!=='complete'),passive:exposure(data,teams),real,worlds};
  }
  return res;
}
console.log(JSON.stringify(weeklyStudy(packet)));
