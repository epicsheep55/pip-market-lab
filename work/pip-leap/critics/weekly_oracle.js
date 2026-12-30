function weeklyRows(data) {
    "use strict";
    const price=x=>{
        if (x===null) return null;
        if(typeof x!=="string" || !/^[0-9]+\.[0-9]{8}$/.test(x)) throw Error("Non-decimal price");
        const r=BigInt(x.replace(".",""));
        if(r===0n) throw Error("Invalid positive price");
        return r;
    };
    const terms=(entry,exit)=>{
        if(entry===null || exit===null) return null;
        const P=723662n;
        const pnl=(p,q,f)=>Number(P*exit*p/(entry*q)-P-f);
        return {raw:pnl(1n,1n,0n), once:pnl(998n,1000n,0n),
                primary:pnl(998n**2n,1000n**2n,6129n),stress:pnl(995n**2n,1000n**2n,6129n)};
    };
    if(data.dates.length!==78||data.dates.some((d,i)=>Date.parse(d)!==Date.UTC(2025,1,1+7*i))) throw Error("Wrong calendar");
    let holes=[];
    const panels={};
    for (const [label,source] of Object.entries(data.raw)) {
        const names=Object.keys(source).sort();
        const groups=[names.slice(0,3),names.slice(3)];
        const quotes={};
        for(const name of names){
            if(source[name].length!==78) throw Error("Wrong name calendar");
            quotes[name]=source[name].map((row,i)=>{
                const keys=i===0?["open0"]:i===77?["open1"]:i===76?["before","open1"]:["open0","before","open1"];
                return Object.fromEntries(keys.map(key=>{
                    const v=price(row[key]);
                    if(v===null) holes.push([name,i,key]);
                    return [key,v];
                }));
            });
        }
        const decisions=[null],rankingGaps={},tied=[];
        for(let i=1;i<=76;i++){
            const ratio=name=>[quotes[name][i].before,quotes[name][i-1].open0];
            const omitted=names.filter(name=>ratio(name).includes(null));
            if(omitted.length){decisions.push(null); rankingGaps[i]=omitted;continue;}
            const best=group=>group.reduce((x,y)=>{
                const [a,b]=ratio(x),[c,d]=ratio(y);
                if(a*d===c*b) tied.push([i,x,y]);
                return a*d>=c*b?x:y;
            });
            decisions.push(groups.map(best));
        }
        const rows=[],status={},invalidPrices={};
        for(let i=3;i<=76;i++){
            const lead=decisions[i];
            if(!lead){status[i]="invalid";continue;}
            if(!decisions[i-1]||!decisions[i-2]){status[i]="blocked";continue;}
            const values=lead.map(name=>terms(quotes[name][i].open1,quotes[name][i+1].open1));
            if(values.includes(null)){status[i]="unpriced";invalidPrices[i]=lead.filter((_,j)=>values[j]===null);continue;}
            const flags=lead.map((name,j)=>+(decisions[i-1][j]===name||decisions[i-2][j]===name));
            status[i]="scored";
            rows.push({i,half:i<40?1:2,names:lead,values,flags,m:flags[0]+flags[1]});
        }
        const hold=Object.fromEntries(names.map(name=>[name,terms(quotes[name][3].open1,quotes[name][77].open1)]));
        panels[label]={groups,decisions,rows,status,rankingGaps,invalidPrices,tied,hold};
    }
    if(JSON.stringify(holes.sort())!==JSON.stringify([...data.invalid].sort())) throw Error("Wrong invalid field ledger");
    return panels;
}

function weeklyControls(rows, mode="primary", detailed=false) {
    if(!rows.length) return null;
    const sum=xs=>xs.reduce((a,b)=>a+b,0);
    const choose=(n,k)=>{
        let x=1n;
        for(let i=1n; i<=BigInt(k); i++) x=x*(BigInt(n-k)+i)/i;
        return x;
    };
    const gcd=(a,b)=>b===0n?(a<0n?-a:a):gcd(b,a%b);
    const F=(a=0n,b=1n)=>{
        if(!b) throw Error("Zero denominator");
        a=BigInt(a); b=BigInt(b);
        const g=gcd(a,b);
        return [a/g,b/g];
    };
    const add=([a,b],[c,d])=>F(a*d+c*b,b*d);
    const negate=([a,b])=>[-a,b];
    const number=([a,b])=>Number(a)/Number(b);
    const serialize=rat=>({exact:rat.join("/"),micro:number(rat)});
    const N=rows.length;
    const mixed=rows.filter(s=>s.m===1).map(s=>({
        i:s.i,key:s.names.join("/"),half:s.half,a:s.flags[0],D:s.values[0][mode]-s.values[1][mode]
    }));
    const stats=rows.map(s=>{
        const [A,B]=s.values.map(v=>v[mode]);
        const [a,b]=s.flags;
        return {i:s.i,delta:-(a*A+b*B),original:A+B,expected:-s.m*(A+B)};
    });
    const actual=F(sum(stats.map(s=>s.delta)),2*N);
    const expectU=F(sum(stats.map(s=>s.expected)),4*N);
    const original=F(sum(stats.map(s=>s.original)),2*N);
    const ignored={};
    for(const s of rows){
        s.names.forEach((base,j)=>{
            ignored[base]=(ignored[base]||0)-s.flags[j]*s.values[j][mode];
        });
    }
    const muted=Object.fromEntries(Object.keys(ignored).sort().map(base=>[
        base,number(add(actual,F(-ignored[base],2*N)))]));
    const best=stats.reduce((a,b)=>a.delta>=b.delta?a:b);
    const result={
        N,M:mixed.length,k:sum(mixed.map(q=>q.a)),
        both:rows.filter(s=>s.m===2).length,neither:rows.filter(s=>!s.m).length,
        original:number(original),after:number(add(original,actual)),skip:number(actual),
        skippedNames:sum(rows.map(s=>s.m)),muted,bestSlot:best.i,
        deleteBest:N>1?(sum(stats.map(s=>s.delta))-best.delta)/(2*(N-1)):null,
        conditions:{}
    };
    let previous=null;
    const specs={
        uniform:q=>"all",global:q=>"all",pair:q=>q.key,pairHalf:q=>q.key+" H"+q.half
    };
    for(const [name,get] of Object.entries(specs)){
        const strata={};
        for(const q of mixed)(strata[get(q)]??=[]).push(q);
        let residual=F(),variance=F(),schedules=1n,movable=0, informative=0, overlap=0;
        const cells={};
        for(const [key,xs] of Object.entries(strata).sort()){
            const n=xs.length, k=sum(xs.map(q=>q.a)), fair=name==="uniform";
            const d=BigInt(sum(xs.map(q=>q.D)));
            const t=BigInt(sum(xs.map(q=>q.a*q.D)));
            const squares=xs.reduce((total,q)=>total+BigInt(q.D)**2n,0n);
            const count=fair?2n**BigInt(n):choose(n,k);
            const r=fair?F(d-2n*t,4*N):F(BigInt(k)*d-BigInt(n)*t,2*N*n);
            const v=fair?F(squares,16*N*N):n===1?F():
                F(BigInt(k*(n-k))*(BigInt(n)*squares-d*d),4*N*N*n*n*(n-1));
            residual=add(residual,r);
            variance=add(variance,v);
            schedules*=count;
            if(count>1n) movable+=n;
            if(v[0]!==0n) informative+=n;
            if(k>0&&k<n) overlap++;
            if(detailed){
                cells[key]={n,k,slots:xs.map(q=>q.i),schedules:count.toString(),
                           centered:r.join("/"),variance:v.join("/")};
            }
        }
        const expected=add(actual,negate(residual));
        if(name==="uniform"&&add(expected,negate(expectU))[0]!==0n)throw Error("Bad fair control");
        const step=previous?add(previous,negate(residual)):F();
        previous=residual;
        result.conditions[name]={
            strata:Object.keys(strata).length,bothDirections:overlap,
            schedules:schedules.toString(),movable,informative,
            expectation:serialize(expected),centered:serialize(residual),
            compositionStep:serialize(step),varianceMicroSquared:variance.join("/"),
            scheduleSD:Math.sqrt(number(variance)),...(detailed?{cells}:{})
        };
    }
    return result;
}

function checkMargins(rows){
    // Combinatorial diagnostic only. No new outcomes or policy are evaluated.
    const mixed=rows.filter(s=>s.m===1);
    const names=[0,1].map(j=>Array.from(new Set(mixed.map(s=>s.names[j]))).sort());
    if(names.some(x=>x.length!==3)) return null;
    const n=Array.from({length:3},()=>[0,0,0]),k=n.map(row=>row.slice());
    for(const s of mixed){
        const i=names[0].indexOf(s.names[0]),j=names[1].indexOf(s.names[1]);
        n[i][j]++;k[i][j]+=s.flags[0];
    }
    const sum=xs=>xs.reduce((x,y)=>x+y,0);
    const R=k.map(sum),C=[0,1,2].map(j=>sum(k.map(row=>row[j])));
    function choose(a,b){
        let out=1;
        for(let j=1;j<=b;++j) out=out*(a-j+1)/j;
        return out;
    }
    const low=n.map(row=>row.slice()),high=n.map(row=>row.map(()=>0));
    let tables=0,assignments=0;
    for(let a=0;a<=n[0][0];a++)for(let b=0;b<=n[0][1];b++)
    for(let c=0;c<=n[1][0];c++)for(let d=0;d<=n[1][1];d++){
        const mat=[[a,b,R[0]-a-b],[c,d,R[1]-c-d],[C[0]-a-c,C[1]-b-d,0]];
        mat[2][2]=R[2]-mat[2][0]-mat[2][1];
        if(mat.some((row,i)=>row.some((v,j)=>v<0||v>n[i][j])))continue;
        let multiple=1;
        mat.forEach((row,i)=>row.forEach((v,j)=>{
            low[i][j]=Math.min(low[i][j],v);high[i][j]=Math.max(high[i][j],v);
            multiple*=choose(n[i][j],v);
        }));
        assignments+=multiple;tables++;
    }
    if(!Number.isSafeInteger(assignments))throw Error("Count not exact");
    return {names,n,k,R,C,tables,assignments,low,high};
}

function weeklyAudit(data){
    "use strict";
    const panels=weeklyRows(data);
    const report={design:data.design,units:"micro per valid start unless otherwise stated",panels:{}};
    for(const [label,p] of Object.entries(panels)){
        const x=p.rows,b=weeklyControls(x,"primary",true);
        const subset=h=>weeklyControls(x.filter(s=>s.half===h));
        const halves=[subset(1),subset(2)];
        const contexts=Object.fromEntries(["raw","once","stress"].map(mode=>[mode,weeklyControls(x,mode)]));
        const hold={};
        for (const mode of ["raw","once","primary","stress"]){
            const total=Object.values(p.hold).reduce((a,y)=>a+y[mode],0);
            hold[mode]={totalMicroSix:total,averageMicro:total/6,pct:100*total/(6*723662)};
        }
        const rowsByCondition={};
        for(const mode of Object.keys(b.conditions)) rowsByCondition[mode]=[];
        for(const s of x){
            // Remove one contribution, refit cell counts, retain all leader histories.
            const r=weeklyControls(x.filter(a=>a.i!==s.i));
            for(const [m,t] of Object.entries(r.conditions)){
                rowsByCondition[m].push({i:s.i,result:t.centered.micro});
            }
        }
        const deletion={};
        for(const [m,list] of Object.entries(rowsByCondition)){
            list.sort((a,b)=>a.result-b.result);
            const base=b.conditions[m].centered.micro;
            deletion[m]={min:list[0],max:list.at(-1),opposite:list.filter(q=>q.result*base<0).map(q=>q.i).sort((a,b)=>a-b)};
        }
        const mutedControl={};
        for(const base of p.groups.flat()){
            // Zero each payoff in both arms, preserving ranks, repeats and denominator.
            const r=weeklyControls(x.map(s=>({...s,values:s.values.map((v,j)=>s.names[j]===base?{primary:0}:v)})));
            if(Math.abs(b.muted[base]-r.skip)>1e-8) throw Error("muting mismatch");
            mutedControl[base]=Object.fromEntries(Object.entries(r.conditions).map(([name,c])=>[name,c.centered.micro]));
        }
        if(Math.abs(halves.reduce((s,h)=>s+h.N*h.conditions.pair.centered.micro,0)/b.N -
                    b.conditions.pairHalf.centered.micro)>1e-8) throw Error("wrong scheduled split");
        const status=Object.fromEntries(Object.entries(p.status).filter(([i,v])=>v!=="scored"));
        report.panels[label]={groups:p.groups,status,rankingGaps:p.rankingGaps,
            invalidPrices:p.invalidPrices,tied:p.tied,hold,primary:b,halves,contexts,
            deletion,mutedControl,marginalCountDiagnostic:marginalSensitivity(x)};
    }
    return report;
}

function marginalSensitivity(rows){
 const R=checkMargins(rows),{n,names}=R,A=R.R,B=R.C,N=rows.length;
 const x=rows.filter(s=>s.m===1);
 const cells=n.map((row,i)=>row.map((_,j)=>{
 const vals=x.filter(s=>s.names[0]===names[0][i]&&s.names[1]===names[1][j]).map(s=>BigInt(s.values[0].primary-s.values[1].primary));
 return [vals.reduce((s,d)=>s+d,0n),vals.reduce((s,d)=>s+d*d,0n)];
 }));
 const S=420n;
 const observed=x.reduce((s,t)=>s+BigInt(t.flags[0]*(t.values[0].primary-t.values[1].primary)),0n);
 const choose=(a,b)=>{let z=1n;for(let j=1;j<=b;j++)z=z*BigInt(a-j+1)/BigInt(j);return z;};
 let count=0n, first=0n,second=0n,within=0n;
 for(let a=0;a<=n[0][0];a++)for(let b=0;b<=n[0][1];b++)
 for(let c=0;c<=n[1][0];c++)for(let d=0;d<=n[1][1];d++){
 const m=[[a,b,A[0]-a-b],[c,d,A[1]-c-d],[B[0]-a-c,B[1]-b-d,0]];
 m[2][2]=A[2]-m[2][0]-m[2][1];
 if(m.some((row,i)=>row.some((v,j)=>v<0||v>n[i][j])))continue;
 let weight=1n,mu=0n,v=0n;
 m.forEach((row,i)=>row.forEach((k,j)=>{
 const size=n[i][j], [sum,sq]=cells[i][j];
 if(!size)return;
 const den=BigInt(size*size*(size-1));
 if(S%BigInt(size)|| (size>1&&S*S%den))throw Error("Need larger exact grid");
 weight*=choose(size,k);
 mu+=S*BigInt(k)*sum/BigInt(size);
 if(size>1)v+=S*S*BigInt(k*(size-k))*(BigInt(size)*sq-sum*sum)/den;
 }));
 count+=weight; first+=weight*mu; second+=weight*mu*mu; within+=weight*v;
 }
 if(Number(count)!==R.assignments) throw Error("Margin check");
 const num=first-observed*S*count,den=BigInt(2*N)*S*count;
 const withinVar=Number(within*count)/Number(den*den),betweenVar=Number(second*count-first*first)/Number(den*den);
 return {...R,centered:Number(num)/Number(den),exact:num+"/"+den,
    varianceWithin:withinVar,varianceBetween:betweenVar,sd:Math.sqrt(withinVar+betweenVar)};
}

function testFrozenWeekly(data){
    "use strict";
    const check=(ok,why)=>{if(!ok) throw Error(why);};
    const report=weeklyAudit(data);
    const {ecosystem:e,mixed:m}=report.panels;
    check(m.primary.N===74 && e.primary.N===52,"panel sizes");
    check(e.halves[0].N===37 && e.halves[1].N===15,"time coverage");
    check(e.status[67]==="unpriced" && !e.status[68],"valuation and history");
    const supports=(x)=>Object.values(x.conditions).map(q=>q.schedules).join(",");
    check(supports(m.primary)==="137438953472,15905368710,233280,15552","mixed identities");
    check(supports(e.primary)==="4294967296,471435600,42000,1440","ecosystem identities");
    check(m.marginalCountDiagnostic.assignments===19264280,"name margins");
    check(e.marginalCountDiagnostic.assignments===538419,"ecosystem margins");
    check(e.halves[1].conditions.pair.centered.exact==="25907/15","late single pair");
    check(m.primary.conditions.pairHalf.centered.exact==="31405/444","small mixed balance");
    check(e.primary.conditions.pairHalf.centered.exact==="-2644423/3120","ecosystem balance");
    check(m.primary.skip<0&&m.primary.muted.ZEC>0,"ZEC leverage");
    // Three assets per group. Starts 35 and 36 seed the two-observation history.
    const path=["xv","au","xv","ab","xb","xb","xb","ab","yu","xu"];
    const synthetic=path.slice(2).map((pair,j)=>{
        const i=j+37;
        const flags=pair.split("").map((s,k)=>+(s===path[j][k]||s===path[j+1][k]));
        return {i,flags,m:flags[0]+flags[1],names:pair.split(""),half:i<=39?1:2,
            values:[{primary:({38:2,42:6,44:-3})[i]||0},{primary:0}]};
    });
    const z=weeklyControls(synthetic);
    check(z.M===3&&z.k===1,"consecutive history");
    const centers=Object.values(z.conditions).map(x=>x.centered.exact).join(",");
    check(centers==="1/32,-1/48,1/8,0/1","conditioning reversal");
    check(z.conditions.global.scheduleSD>z.conditions.uniform.scheduleSD,"conditioning can increase variance");
    return report;
}

if(typeof module!=="undefined")module.exports={weeklyRows,weeklyControls,weeklyAudit,testFrozenWeekly};
