function runTieStudy(){
 'use strict';
 const labels={P:'Pump',W:'Pump',D:'Pump',R:'Raydium',O:'Other',X:'Other'};
 const row=(type,id,market=id,tie=0)=>({type,id,market,tie,venue:labels[type],hint:'PW'.includes(type),blocked:'DRO'.includes(type),strength:type==='P'?2:type==='W'?1:0});
 const quality=(s,strict=false)=>s.flatMap((r,j)=>r.hint?[[r.id,r.strength,strict?j:null]]:[]);
 const sig=(s,strict)=>JSON.stringify(quality(s,strict));
 const breadth=(s,key)=>new Set(s.map(x=>x[key])).size;
 const view=(s,k)=>s.map(x=>x[k]);
 function eligible(s,q,p){
  return p.canonical&&p.remaining&&!p.flagged&&!s.some(r=>r.id===q.id)
    &&p.marketAge>=0&&p.marketAge<=90&&p.discoveryAge>=0&&p.discoveryAge<=120&&p.onTime;
 }
 function compare(s,q,p,mode='seat'){
   const strict=mode!=='order';
   const out={original:s,parked:s,proposed:s,tries:0};
   if(!eligible(s,q,p))return out;
   out.tries++;
   const blocks=s.map((r,i)=>[r,i]).filter(([r])=>r.blocked).sort(([r,i],[o,j])=>r.tie-o.tie||i-j);
   const weak=s.findIndex(r=>r.type==='W');
   const victim=blocks.length?blocks[0][1]:(weak!==-1&&q.hint&&s.filter(r=>r.hint).length>1?weak:-1);
   if(victim===-1)return out;
   const swap=i=>s.map((r,k)=>k===i?q:r);
   const baseline=swap(victim);
   out.parked=baseline;out.proposed=baseline;
   for(const [r,i] of blocks){
     if(r.tie!==s[victim].tie||i===victim)continue;
     const c=swap(i);
     if(mode==='pin'){
       c[victim]=q;
       c[i]=s[victim];
     }
     if(sig(c,strict)!==sig(baseline,strict))continue;
     if(breadth(c,'market')<breadth(baseline,'market'))continue;
     if(breadth(c,'venue')>breadth(out.proposed,'venue'))out.proposed=c;
   }
   return out;
 }
 const ok={canonical:true,remaining:true,flagged:false,marketAge:90,discoveryAge:120,onTime:true};
 const bad=[{marketAge:91},{discoveryAge:121},{flagged:true},{canonical:false},{remaining:false},{marketAge:-1},{discoveryAge:-1},{onTime:false}];
 function assert(x,msg){if(!x)throw Error(msg)}
 const totals={};
 for(const mode of ['order','seat','pin']){
   const t=totals[mode]={n:0,changed:0,old:[0,0,0],new:[0,0,0],rescued:0,added:0,invalid:0,examples:[],shifts:0};
   for(const a of 'PWDROX')for(const b of 'PWDROX')for(const c of 'PWDROX')
     for(const d of 'PDRO')for(const market of [0,1,2,3])for(const ranks of [[0,0,0],[0,1,2]]){
        const s=[a,b,c].map((type,i)=>row(type,i,i,ranks[i]));
        const q=row(d,3,market);
        const z=compare(s,q,ok,mode);
        const {parked,proposed}=z;
        assert(z.tries<=1&&proposed.length===3&&breadth(proposed,'id')===3,'capacity');
        assert(sig(parked,mode!=='order')===sig(proposed,mode!=='order'),'identity and hint quality');
        assert(quality(parked).length>=quality(s).length,'parked hint reduction');
        assert(breadth(proposed,'market')>=breadth(parked,'market'),'market concentration');
        const pre=breadth(s,'venue'),post=breadth(parked,'venue'),alt=breadth(proposed,'venue');
        assert(alt>=post,'label loss');
        t.n++;t.old[post-pre+1]++;t.new[alt-pre+1]++;
        if(post<alt){
          t.changed++;
          if(post<pre)t.rescued++;else t.added++;
          if(sig(parked,true)!==sig(proposed,true))t.shifts++;
          assert(ranks[1]===0,'priority inversion');
          if(t.examples.length<3)t.examples.push({a,b,c,d,market,p:view(parked,'id'),q:view(proposed,'id')});
        }else assert(parked===proposed,'changed on tie');
        for(const invalid of bad){
          const badRun=compare(s,q,{...ok,...invalid},mode);
          assert(badRun.tries===0&&badRun.proposed===s,'invalid accepted');
          t.invalid++;
        }
        const dup=compare(s,{...q,id:0},ok,mode);
        assert(dup.tries===0&&dup.proposed===s,'duplicate');
        t.invalid++;
     }
 }
 return totals;
}
console.log(JSON.stringify(runTieStudy(),null,2));
